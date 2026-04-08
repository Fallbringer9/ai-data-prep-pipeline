"""
Serverless text-to-CSV data preparation pipeline — AWS CDK stack.

Resources created:
- One S3 bucket (input/ and output/ are logical prefixes, not separate buckets)
- One Lambda Layer (third-party runtime dependencies)
- Four Lambda functions (one per pipeline step)
- Minimal IAM policies per Lambda
- Step Functions state machine orchestrating the four steps
- EventBridge rule triggering the state machine on S3 object creation

Not included:
- Alarms / dashboards
- VPC

Packaging strategy:
    Dependencies and application code are separated into two distinct assets.

    Layer asset  (/asset-output/python/):
        pip install -r requirements-lambda.txt --target /asset-output/python
        → boto3, strands-agents, and their transitive deps land under python/
        Lambda automatically adds /opt/python to sys.path, so all packages
        are importable without any path manipulation.

    Code asset  (/asset-output/):
        cp -r src     → /asset-output/src
        cp -r lambdas → /asset-output/lambdas
        No pip install — dependencies come from the layer.

    Final /var/task layout:
        lambdas/
            __init__.py
            load_and_validate/handler.py  __init__.py
            preprocess/handler.py         __init__.py
            analyze/handler.py            __init__.py
            save_csv/handler.py           __init__.py
        src/
            application/  domain/  infrastructure/  shared/

    /opt/python/ (from layer):
        boto3/  strands/  strands_agents/  botocore/  ...

    Docker must be running during cdk synth / cdk deploy.
"""

import os

import aws_cdk as cdk
from aws_cdk import (
    aws_events as events,
    aws_events_targets as event_targets,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
)
from constructs import Construct

# Repo root is two levels above this file (infrastructure/cdk/pipeline_stack.py)
REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))

# Runtime shared by all four Lambdas
PYTHON_RUNTIME = lambda_.Runtime.PYTHON_3_12

# Architecture — x86_64 is used consistently across all Lambdas and the
# dependency layer. The Docker bundling image must build native wheels for
# the same ISA; we pass platform="linux/amd64" explicitly so that pip
# installs x86_64 wheels even when the build machine is Apple Silicon (ARM).
# Mixing architectures (e.g. ARM layer + x86 Lambda) causes native extension
# failures like "No module named 'pydantic_core._pydantic_core'".
LAMBDA_ARCH = lambda_.Architecture.X86_64
DOCKER_PLATFORM = "linux/amd64"

# Default memory / timeout values
DEFAULT_MEMORY_MB = 256
DEFAULT_TIMEOUT = cdk.Duration.seconds(30)
ANALYZE_MEMORY_MB = 512
ANALYZE_TIMEOUT = cdk.Duration.seconds(120)  # Bedrock latency budget

# Files/folders excluded from both assets
_COMMON_EXCLUDES = [
    ".venv",
    ".git",
    ".kiro",
    ".vscode",
    ".pytest_cache",
    "**/__pycache__",
    "**/*.pyc",
    "tests",
    "docs",
    "events",
    "infrastructure/cdk",
]


def _make_deps_layer(scope: cdk.Stack) -> lambda_.LayerVersion:
    """
    Build a Lambda Layer containing all third-party runtime dependencies.

    The layer asset installs packages into /asset-output/python/ which is
    the required structure for a Python Lambda Layer. Lambda adds /opt/python
    to sys.path automatically, making every installed package importable.

    requirements-lambda.txt contains:
        boto3>=1.34.0
        strands-agents>=1.0.0
    """
    layer_code = lambda_.Code.from_asset(
        REPO_ROOT,
        exclude=_COMMON_EXCLUDES,
        bundling=cdk.BundlingOptions(
            # Use the official Lambda build image and pin the platform so pip
            # fetches x86_64 wheels regardless of the host machine architecture.
            image=PYTHON_RUNTIME.bundling_image,
            platform=DOCKER_PLATFORM,
            command=[
                "bash", "-c",
                # Lambda Layer Python packages must live under python/
                # so the runtime adds /opt/python to sys.path.
                "pip install --no-cache-dir"
                " -r /asset-input/requirements-lambda.txt"
                " --target /asset-output/python",
            ],
        ),
    )

    return lambda_.LayerVersion(
        scope,
        "PipelineDepsLayer",
        layer_version_name="pipeline-runtime-deps",
        code=layer_code,
        compatible_runtimes=[PYTHON_RUNTIME],
        compatible_architectures=[LAMBDA_ARCH],
        description="boto3 + strands-agents runtime dependencies for the pipeline (x86_64)",
    )


def _make_app_code() -> lambda_.AssetCode:
    """
    Build the application code asset (no pip install — deps come from the layer).

    Produces:
        /asset-output/src/      ← application / domain / infrastructure / shared
        /asset-output/lambdas/  ← handler entry points
    """
    return lambda_.Code.from_asset(
        REPO_ROOT,
        exclude=_COMMON_EXCLUDES,
        bundling=cdk.BundlingOptions(
            image=PYTHON_RUNTIME.bundling_image,
            command=[
                "bash", "-c",
                " && ".join([
                    "cp -r /asset-input/src /asset-output/src",
                    "cp -r /asset-input/lambdas /asset-output/lambdas",
                ]),
            ],
        ),
    )


class PipelineStack(cdk.Stack):
    """
    Full pipeline stack: S3 → EventBridge → Step Functions → 4 Lambdas → S3.

    Trigger: S3 PutObject on input/*.txt
    Output:  CSV written to output/{stem}_{execution_id}.csv
    """

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ------------------------------------------------------------------ #
        # S3 bucket                                                            #
        # ------------------------------------------------------------------ #
        bucket = s3.Bucket(
            self,
            "PipelineBucket",
            bucket_name=f"text-to-csv-pipeline-{self.account}-{self.region}",
            removal_policy=cdk.RemovalPolicy.RETAIN,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
        )

        # ------------------------------------------------------------------ #
        # Lambda Layer — third-party runtime dependencies                     #
        # ------------------------------------------------------------------ #
        deps_layer = _make_deps_layer(self)

        # Application code asset — source only, no pip deps.
        code = _make_app_code()

        # Common environment variables — names match settings.py exactly.
        # AWS_REGION is reserved by the Lambda runtime; do not set it manually.
        common_env = {
            "BUCKET_NAME": bucket.bucket_name,
        }

        # ------------------------------------------------------------------ #
        # Lambda 1 — load_and_validate                                        #
        # ------------------------------------------------------------------ #
        load_and_validate_fn = lambda_.Function(
            self,
            "LoadAndValidateFn",
            function_name="pipeline-load-and-validate",
            runtime=PYTHON_RUNTIME,
            architecture=LAMBDA_ARCH,
            code=code,
            handler="lambdas.load_and_validate.handler.lambda_handler",
            layers=[deps_layer],
            memory_size=DEFAULT_MEMORY_MB,
            timeout=DEFAULT_TIMEOUT,
            environment={
                **common_env,
                "MAX_FILE_SIZE_BYTES": str(100 * 1024),
            },
            description="Pipeline step 1: load and validate the input .txt file",
        )

        bucket.grant_read(load_and_validate_fn, "input/*")

        # ------------------------------------------------------------------ #
        # Lambda 2 — preprocess                                               #
        # ------------------------------------------------------------------ #
        preprocess_fn = lambda_.Function(
            self,
            "PreprocessFn",
            function_name="pipeline-preprocess",
            runtime=PYTHON_RUNTIME,
            architecture=LAMBDA_ARCH,
            code=code,
            handler="lambdas.preprocess.handler.lambda_handler",
            layers=[deps_layer],
            memory_size=DEFAULT_MEMORY_MB,
            timeout=DEFAULT_TIMEOUT,
            environment=common_env,
            description="Pipeline step 2: normalise and clean the raw text",
        )
        # No S3 or external service access needed for preprocessing

        # ------------------------------------------------------------------ #
        # Lambda 3 — analyze                                                  #
        # ------------------------------------------------------------------ #
        analyze_fn = lambda_.Function(
            self,
            "AnalyzeFn",
            function_name="pipeline-analyze",
            runtime=PYTHON_RUNTIME,
            architecture=LAMBDA_ARCH,
            code=code,
            handler="lambdas.analyze.handler.lambda_handler",
            layers=[deps_layer],
            memory_size=ANALYZE_MEMORY_MB,
            timeout=ANALYZE_TIMEOUT,
            environment={
                **common_env,
                "BEDROCK_MODEL_ID": "anthropic.claude-3-haiku-20240307-v1:0",
            },
            description="Pipeline step 3: AI feature extraction via Strands + Bedrock",
        )

        # Bedrock IAM — direct foundation model access, no inference profile.
        # Claude 3 Haiku is available on-demand in eu-west-3 without cross-region routing.
        analyze_fn.add_to_role_policy(
            iam.PolicyStatement(
                sid="BedrockInvokeModel",
                effect=iam.Effect.ALLOW,
                actions=[
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                    "bedrock:Converse",
                    "bedrock:ConverseStream",
                ],
                resources=[
                    f"arn:aws:bedrock:{self.region}::foundation-model/"
                    "anthropic.claude-3-haiku-20240307-v1:0"
                ],
            )
        )

        # ------------------------------------------------------------------ #
        # Lambda 4 — save_csv                                                 #
        # ------------------------------------------------------------------ #
        save_csv_fn = lambda_.Function(
            self,
            "SaveCsvFn",
            function_name="pipeline-save-csv",
            runtime=PYTHON_RUNTIME,
            architecture=LAMBDA_ARCH,
            code=code,
            handler="lambdas.save_csv.handler.lambda_handler",
            layers=[deps_layer],
            memory_size=DEFAULT_MEMORY_MB,
            timeout=DEFAULT_TIMEOUT,
            environment=common_env,
            description="Pipeline step 4: write the final CSV to S3 output/",
        )

        bucket.grant_write(save_csv_fn, "output/*")

        # ------------------------------------------------------------------ #
        # Step Functions — orchestration                                       #
        # ------------------------------------------------------------------ #
        _retry = dict(
            errors=["States.ALL"],
            interval=cdk.Duration.seconds(2),
            max_attempts=2,
            backoff_rate=2.0,
        )

        step_load = tasks.LambdaInvoke(
            self, "LoadAndValidate",
            lambda_function=load_and_validate_fn,
            result_path="$",
            payload_response_only=True,
            retry_on_service_exceptions=False,
        ).add_retry(**_retry)

        step_preprocess = tasks.LambdaInvoke(
            self, "Preprocess",
            lambda_function=preprocess_fn,
            result_path="$",
            payload_response_only=True,
            retry_on_service_exceptions=False,
        ).add_retry(**_retry)

        step_analyze = tasks.LambdaInvoke(
            self, "Analyze",
            lambda_function=analyze_fn,
            result_path="$",
            payload_response_only=True,
            retry_on_service_exceptions=False,
        ).add_retry(**_retry)

        step_save_csv = tasks.LambdaInvoke(
            self, "SaveCsv",
            lambda_function=save_csv_fn,
            result_path="$",
            payload_response_only=True,
            retry_on_service_exceptions=False,
        ).add_retry(**_retry)

        pipeline_chain = (
            step_load
            .next(step_preprocess)
            .next(step_analyze)
            .next(step_save_csv)
        )

        sm_log_group = logs.LogGroup(
            self,
            "PipelineStateMachineLogs",
            log_group_name="/aws/states/text-to-csv-pipeline",
            removal_policy=cdk.RemovalPolicy.DESTROY,
            retention=logs.RetentionDays.ONE_MONTH,
        )

        state_machine = sfn.StateMachine(
            self, "PipelineStateMachine",
            state_machine_name="text-to-csv-pipeline-sm",
            state_machine_type=sfn.StateMachineType.STANDARD,
            definition_body=sfn.DefinitionBody.from_chainable(pipeline_chain),
            timeout=cdk.Duration.minutes(5),
            logs=sfn.LogOptions(
                destination=sm_log_group,
                level=sfn.LogLevel.ALL,
                include_execution_data=True,
            ),
        )

        # ------------------------------------------------------------------ #
        # EventBridge — S3 → Step Functions trigger                           #
        # ------------------------------------------------------------------ #
        # S3 emits "Object Created" events to EventBridge when the bucket has
        # event notifications enabled. The rule filters on:
        #   - source bucket name
        #   - key prefix "input/" (catches all .txt uploads to that prefix)
        #
        # The input transformer maps the S3 event fields to the canonical
        # pipeline payload shape that Lambda 1 expects.
        # execution_id is seeded from the EventBridge event id so each
        # execution has a stable, unique identifier from the start.

        # Enable S3 → EventBridge notifications on the existing bucket.
        bucket.enable_event_bridge_notification()

        # IAM role that EventBridge assumes to start Step Functions executions.
        eb_role = iam.Role(
            self,
            "EventBridgeSfnRole",
            assumed_by=iam.ServicePrincipal("events.amazonaws.com"),
            description="Allows EventBridge to start the text-to-csv pipeline state machine",
        )
        state_machine.grant_start_execution(eb_role)

        # Input transformer: reshape the S3 event into the canonical payload.
        # events.EventField.from_path() extracts values from the raw EventBridge
        # event using JsonPath; RuleTargetInput.from_object builds the final
        # JSON structure that Step Functions receives as its execution input.
        pipeline_input = events.RuleTargetInput.from_object({
                "metadata": {
                    "bucket":       events.EventField.from_path("$.detail.bucket.name"),
                    "key":          events.EventField.from_path("$.detail.object.key"),
                    "file_name":    "",
                    "execution_id": events.EventField.from_path("$.id"),
                    "event_time":   events.EventField.from_path("$.time"),
                },
                "content":  {},
                "features": {},
                "analysis": {},
                "output":   {},
            })

        events.Rule(
            self,
            "S3ToPipelineRule",
            rule_name="text-to-csv-s3-trigger",
            description="Starts the pipeline state machine when a .txt file lands in input/",
            event_pattern=events.EventPattern(
                source=["aws.s3"],
                detail_type=["Object Created"],
                detail={
                    "bucket": {"name": [bucket.bucket_name]},
                    # Filter to the input/ prefix; .txt suffix check is done
                    # by Lambda 1 (InvalidFileTypeError) to keep the rule simple.
                    "object": {"key": [{"prefix": "input/"}]},
                },
            ),
            targets=[
                event_targets.SfnStateMachine(
                    state_machine,
                    role=eb_role,
                    input=pipeline_input,
                )
            ],
        )

        # ------------------------------------------------------------------ #
        # Stack outputs                                                        #
        # ------------------------------------------------------------------ #
        cdk.CfnOutput(self, "BucketName", value=bucket.bucket_name)
        cdk.CfnOutput(self, "LoadAndValidateFnArn", value=load_and_validate_fn.function_arn)
        cdk.CfnOutput(self, "PreprocessFnArn", value=preprocess_fn.function_arn)
        cdk.CfnOutput(self, "AnalyzeFnArn", value=analyze_fn.function_arn)
        cdk.CfnOutput(self, "SaveCsvFnArn", value=save_csv_fn.function_arn)
        cdk.CfnOutput(self, "StateMachineArn", value=state_machine.state_machine_arn)
