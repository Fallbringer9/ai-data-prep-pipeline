#!/usr/bin/env python3
"""
CDK entry point for the serverless text-to-CSV pipeline.

Deploy with:
    cdk deploy --profile admin-bootstrap


"""

import os

import aws_cdk as cdk

from pipeline_stack import PipelineStack

app = cdk.App()

PipelineStack(
    app,
    "TextToCsvPipelineStack",
    env=cdk.Environment(
        account=os.environ["CDK_DEFAULT_ACCOUNT"],
        region=os.environ["CDK_DEFAULT_REGION"],
    ),
    description="V1 serverless text-to-CSV data preparation pipeline",
)

app.synth()
