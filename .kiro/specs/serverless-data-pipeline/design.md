# Design Document: Serverless Data Preparation Pipeline (V1)

## Overview

This pipeline ingests a `.txt` file uploaded to S3, preprocesses the raw text, extracts structured semantic features using an AI agent (Strands + AWS Bedrock), and writes a CSV file to S3 for downstream analytics and machine learning. The system is fully serverless, event-driven, and orchestrated by AWS Step Functions. There is no database, no frontend, and no conversational AI component — the AI agent is used exclusively as a deterministic structured feature extractor.

Input files are limited to 100 KB in V1. This constraint is intentional: the pipeline passes text through Step Functions state payloads, which have a 256 KB state size limit. Keeping the input well below that limit ensures the full payload (text + metadata + analysis results) remains safely within bounds without requiring intermediate S3 artifacts between steps.

The codebase follows a lightweight hexagonal architecture: Lambda handlers are thin adapters, business logic lives in application use cases, and all external service interactions are abstracted behind ports and infrastructure adapters.

---

## Architecture

### Trigger Path

S3 does **not** trigger Step Functions directly. The correct flow is:

```
S3 PutObject (.txt in input/)
  → EventBridge rule (matches s3:ObjectCreated on input/*.txt)
    → Step Functions state machine
      → Lambda 1 → Lambda 2 → Lambda 3 → Lambda 4
```

An EventBridge rule listens for `Object Created` events on the input bucket/prefix and starts a new Step Functions execution, passing the bucket and key as input.

### High-Level Component Diagram

```mermaid
graph TD
    S3_IN["S3 Bucket\n(input/ prefix)"]
    EB["EventBridge Rule\n(s3:ObjectCreated)"]
    SF["AWS Step Functions\nState Machine"]
    L1["Lambda 1\nload_and_validate_text"]
    L2["Lambda 2\npreprocess_text"]
    L3["Lambda 3\nanalyze_text_with_agent"]
    L4["Lambda 4\nsave_csv"]
    BEDROCK["AWS Bedrock\n(via Strands Agent)"]
    S3_OUT["S3 Bucket\n(output/ prefix)"]

    S3_IN -->|PutObject event| EB
    EB -->|StartExecution| SF
    SF --> L1
    L1 --> L2
    L2 --> L3
    L3 -->|Invoke model| BEDROCK
    BEDROCK -->|Structured JSON response| L3
    L3 --> L4
    L4 --> S3_OUT
```

### Sequence Diagram — Happy Path

```mermaid
sequenceDiagram
    participant S3 as S3 (input/)
    participant EB as EventBridge
    participant SF as Step Functions
    participant L1 as Lambda 1
    participant L2 as Lambda 2
    participant L3 as Lambda 3
    participant BD as Bedrock (Strands)
    participant L4 as Lambda 4
    participant S3O as S3 (output/)

    S3->>EB: PutObject event (*.txt in input/)
    EB->>SF: StartExecution with {bucket, key, event_time, execution_id}
    SF->>L1: Invoke with initial event
    L1-->>SF: Enriched payload (metadata + content.raw_text)
    SF->>L2: Invoke with L1 output
    L2-->>SF: Enriched payload (content.cleaned_text added, content.raw_text removed, features populated)
    SF->>L3: Invoke with L2 output
    L3->>BD: Structured extraction prompt
    BD-->>L3: Strict JSON analysis result
    L3-->>SF: Enriched payload (analysis populated)
    SF->>L4: Invoke with L3 output
    L4->>S3O: Write CSV file
    L4-->>SF: Completion payload (output populated)
```

---

## AWS Component Responsibilities

| Component      | Responsibility                                                                                                        |
| -------------- | --------------------------------------------------------------------------------------------------------------------- |
| S3 (input/)    | Stores incoming `.txt` files; emits ObjectCreated events to EventBridge                                               |
| EventBridge    | Routes S3 events matching `input/*.txt` to Step Functions via a managed rule                                          |
| Step Functions | Orchestrates the 4-Lambda sequence; manages state passing, retries, and error routing                                 |
| Lambda 1       | Loads the file from S3, validates format and size, populates `metadata` and `content.raw_text`                        |
| Lambda 2       | Cleans and normalises the text; removes `content.raw_text`; populates `content.cleaned_text` and `features` (metrics) |
| Lambda 3       | Calls Strands agent backed by Bedrock; populates `analysis` with all AI-generated outputs                             |
| Lambda 4       | Assembles the final CSV row from the enriched payload; writes to S3 output/; populates `output`                       |
| AWS Bedrock    | Hosts the foundation model used by the Strands agent for feature extraction                                           |
| IAM Roles      | Least-privilege roles per Lambda; Step Functions execution role; EventBridge role                                     |

---

## Canonical Payload Structure

Each Lambda receives the full accumulated payload and returns an **enriched** version. Fields are grouped by responsibility into top-level namespaces. No step removes previously valid fields **except** Lambda 2, which explicitly removes `content.raw_text` after preprocessing (see rationale below).

```json
{
  "metadata": {
    "bucket": "...",
    "key": "...",
    "file_name": "...",
    "execution_id": "...",
    "event_time": "..."
  },
  "content": {},
  "features": {},
  "analysis": {},
  "output": {}
}
```

| Namespace  | Populated by             | Purpose                                                                                 |
| ---------- | ------------------------ | --------------------------------------------------------------------------------------- |
| `metadata` | Initial event + Lambda 1 | File identity, traceability, and validation timestamps                                  |
| `content`  | Lambda 1 & 2             | Text only: `raw_text` (L1), then `cleaned_text` (L2, after removing `raw_text`)         |
| `features` | Lambda 2                 | Non-AI derived metrics: word count, char count, preprocessing notes                     |
| `analysis` | Lambda 3                 | All AI-generated outputs: category, priority, keywords, summary, needs_review, entities |
| `output`   | Lambda 4                 | Output file location and write timestamp                                                |

### Namespace Boundary Rule

- `content` holds **text only** — no metrics, no derived data
- `features` holds **non-AI derived metrics** — computed deterministically from the text, no model involved
- `analysis` holds **all LLM outputs** — every field produced by the Strands agent belongs here

### Data Flow Summary

```
Initial Event
  └─► Lambda 1 populates:
        metadata.file_name, metadata.file_size_bytes, metadata.detected_encoding, metadata.validated_at
        content.raw_text
      └─► Lambda 2 adds:
            content.cleaned_text
            features.word_count, features.char_count, features.preprocessing_notes
            REMOVES content.raw_text  ← intentional (see below)
          └─► Lambda 3 adds:
                analysis.category, analysis.priority, analysis.needs_review
                analysis.summary, analysis.keywords, analysis.entities
              └─► Lambda 4 adds:
                    output.s3_key, output.csv_written_at
                    └─► Step Functions marks execution SUCCESS
```

### Why Lambda 2 Removes `raw_text`

`content.raw_text` is loaded by Lambda 1 solely so Lambda 2 can preprocess it. Once `content.cleaned_text` exists, `raw_text` has no further role in the pipeline and carries significant payload weight (up to 100 KB of text). Keeping it would:

- Bloat every subsequent Step Functions state transition (Step Functions has a 256 KB state size limit)
- Risk passing raw unprocessed text to the AI model by mistake
- Violate data-discipline: downstream steps should only see the canonical cleaned form

Lambda 2 therefore explicitly deletes `content.raw_text` before returning its output. This is the **only** intentional field removal in the pipeline.

---

## JSON Contracts

### Initial Event (Step Functions input)

Produced by EventBridge from the S3 PutObject notification.

```json
{
  "metadata": {
    "bucket": "my-pipeline-bucket",
    "key": "input/report_2024_q1.txt",
    "file_name": "",
    "execution_id": "exec-abc123",
    "event_time": "2024-01-15T10:30:00Z"
  },
  "content": {},
  "features": {},
  "analysis": {},
  "output": {}
}
```

`file_name` is populated by Lambda 1. `content`, `features`, `analysis`, and `output` start empty and are progressively enriched.

| Field                   | Type              | Required | Description                                                      |
| ----------------------- | ----------------- | -------- | ---------------------------------------------------------------- |
| `metadata.bucket`       | string            | yes      | S3 bucket name                                                   |
| `metadata.key`          | string            | yes      | Full S3 object key, must start with `input/` and end with `.txt` |
| `metadata.execution_id` | string            | yes      | Step Functions execution ID for traceability                     |
| `metadata.event_time`   | string (ISO 8601) | yes      | Timestamp of the S3 event                                        |

---

### Lambda 1 Output — `load_and_validate_text`

```json
{
  "metadata": {
    "bucket": "my-pipeline-bucket",
    "key": "input/report_2024_q1.txt",
    "file_name": "report_2024_q1.txt",
    "execution_id": "exec-abc123",
    "event_time": "2024-01-15T10:30:00Z",
    "file_size_bytes": 48210,
    "detected_encoding": "utf-8",
    "validated_at": "2024-01-15T10:30:02Z"
  },
  "content": {
    "raw_text": "Full content of the file as a UTF-8 string..."
  },
  "features": {},
  "analysis": {},
  "output": {}
}
```

| Field                        | Type              | Description                                   |
| ---------------------------- | ----------------- | --------------------------------------------- |
| `metadata.file_name`         | string            | Basename extracted from the S3 key            |
| `metadata.file_size_bytes`   | integer           | Size of the S3 object in bytes                |
| `metadata.detected_encoding` | string            | Detected or assumed encoding (e.g. `"utf-8"`) |
| `metadata.validated_at`      | string (ISO 8601) | Timestamp of successful validation            |
| `content.raw_text`           | string            | Full file content, UTF-8 decoded              |

---

### Lambda 2 Output — `preprocess_text`

`content.raw_text` is **removed** in this step. `content` retains only `cleaned_text`. Preprocessing metrics are placed in `features`.

```json
{
  "metadata": {
    "bucket": "my-pipeline-bucket",
    "key": "input/report_2024_q1.txt",
    "file_name": "report_2024_q1.txt",
    "execution_id": "exec-abc123",
    "event_time": "2024-01-15T10:30:00Z",
    "file_size_bytes": 48210,
    "detected_encoding": "utf-8",
    "validated_at": "2024-01-15T10:30:02Z"
  },
  "content": {
    "cleaned_text": "Normalised and cleaned version of the text..."
  },
  "features": {
    "word_count": 812,
    "char_count": 4650,
    "preprocessing_notes": [
      "removed_extra_whitespace",
      "normalised_line_endings"
    ]
  },
  "analysis": {},
  "output": {}
}
```

| Field                          | Type     | Description                                                       |
| ------------------------------ | -------- | ----------------------------------------------------------------- |
| `content.cleaned_text`         | string   | Text after normalisation (whitespace, encoding artefacts removed) |
| `features.word_count`          | integer  | Number of whitespace-delimited tokens in `cleaned_text`           |
| `features.char_count`          | integer  | Character count of `cleaned_text`                                 |
| `features.preprocessing_notes` | string[] | List of transformations applied (for auditability)                |

Note: `content.raw_text` is absent from this point forward.

---

### Lambda 3 Output — `analyze_text_with_agent`

All AI-generated outputs are placed under `analysis`. `features` retains only the non-AI metrics from Lambda 2.

```json
{
  "metadata": {
    "bucket": "my-pipeline-bucket",
    "key": "input/report_2024_q1.txt",
    "file_name": "report_2024_q1.txt",
    "execution_id": "exec-abc123",
    "event_time": "2024-01-15T10:30:00Z",
    "file_size_bytes": 48210,
    "detected_encoding": "utf-8",
    "validated_at": "2024-01-15T10:30:02Z"
  },
  "content": {
    "cleaned_text": "Normalised and cleaned version of the text..."
  },
  "features": {
    "word_count": 812,
    "char_count": 4650,
    "preprocessing_notes": [
      "removed_extra_whitespace",
      "normalised_line_endings"
    ]
  },
  "analysis": {
    "category": "financial_report",
    "priority": "high",
    "needs_review": false,
    "summary": "Quarterly financial report covering Q1 2024 revenue and expenses.",
    "keywords": ["revenue", "Q1", "expenses", "forecast"],
    "entities": ["ACME Corp", "John Smith", "New York"]
  },
  "output": {}
}
```

| Field                   | Type     | Allowed Values                                                                   | Description                                 |
| ----------------------- | -------- | -------------------------------------------------------------------------------- | ------------------------------------------- |
| `analysis.category`     | string   | `financial_report`, `legal_document`, `technical_doc`, `correspondence`, `other` | Document category                           |
| `analysis.priority`     | string   | `low`, `medium`, `high`                                                          | Processing priority signal                  |
| `analysis.needs_review` | boolean  | `true` / `false`                                                                 | Whether a human should review this document |
| `analysis.summary`      | string   | max 500 chars                                                                    | One-sentence to short-paragraph summary     |
| `analysis.keywords`     | string[] | 1–20 items, each ≤ 50 chars                                                      | Key terms extracted from the text           |
| `analysis.entities`     | string[] | 0–30 items, each ≤ 100 chars                                                     | Named entities (people, orgs, locations)    |

---

### Lambda 4 Output — `save_csv`

```json
{
  "metadata": {
    "bucket": "my-pipeline-bucket",
    "key": "input/report_2024_q1.txt",
    "file_name": "report_2024_q1.txt",
    "execution_id": "exec-abc123",
    "event_time": "2024-01-15T10:30:00Z",
    "file_size_bytes": 48210,
    "detected_encoding": "utf-8",
    "validated_at": "2024-01-15T10:30:02Z"
  },
  "content": {
    "cleaned_text": "Normalised and cleaned version of the text..."
  },
  "features": {
    "word_count": 812,
    "char_count": 4650,
    "preprocessing_notes": [
      "removed_extra_whitespace",
      "normalised_line_endings"
    ]
  },
  "analysis": {
    "category": "financial_report",
    "priority": "high",
    "needs_review": false,
    "summary": "Quarterly financial report covering Q1 2024 revenue and expenses.",
    "keywords": ["revenue", "Q1", "expenses", "forecast"],
    "entities": ["ACME Corp", "John Smith", "New York"]
  },
  "output": {
    "s3_key": "output/report_2024_q1_exec-abc123.csv",
    "csv_written_at": "2024-01-15T10:30:15Z"
  }
}
```

| Field                   | Type              | Description                         |
| ----------------------- | ----------------- | ----------------------------------- |
| `output.s3_key`         | string            | Full S3 key of the written CSV file |
| `output.csv_written_at` | string (ISO 8601) | Timestamp of successful CSV write   |

---

## AI Prompt Specification (Lambda 3)

Lambda 3 sends `content.cleaned_text` to the Strands agent backed by AWS Bedrock. The prompt is designed to produce **only valid JSON** with no surrounding text, markdown, or commentary.

### Prompt Strategy

The system prompt and user prompt are kept separate. The system prompt establishes strict output constraints; the user prompt provides the document text.

**System Prompt:**

```
You are a document classification and feature extraction engine.
Your output must be a single valid JSON object and nothing else.
Do not include markdown formatting, code fences, explanations, preamble, or any text before or after the JSON.
If you are uncertain about a value, use the specified default rather than guessing or omitting the field.
Non-compliant output will be rejected.
```

**User Prompt Template:**

```
Extract structured features from the following document text.

Return ONLY a JSON object with this exact shape:

{
  "category": "<one of: financial_report | legal_document | technical_doc | correspondence | other>",
  "priority": "<one of: low | medium | high>",
  "needs_review": <true | false>,
  "summary": "<string, max 500 characters, plain text>",
  "keywords": ["<string>", ...],
  "entities": ["<string>", ...]
}

Field rules:
- category: must be exactly one of the allowed values; use "other" if uncertain
- priority: must be exactly one of low, medium, high; use "low" if uncertain
- needs_review: boolean true if the document contains ambiguous, sensitive, or conflicting content; false otherwise
- summary: one sentence to short paragraph summarising the document; plain text only; max 500 characters
- keywords: list of 1 to 20 key terms; each term max 50 characters; no duplicates
- entities: list of 0 to 30 named entities (people, organisations, locations); each max 100 characters

Document text:
"""
{cleaned_text}
"""
```

### Output Validation

Lambda 3 validates the model response before enriching the payload. Validation steps:

1. Attempt `json.loads()` on the raw response string — if it fails, raise `AgentOutputParseError`
2. Assert all required fields are present — if any are missing, raise `AgentOutputValidationError`
3. Assert `category` is one of the five allowed enum values
4. Assert `priority` is one of `low`, `medium`, `high`
5. Assert `needs_review` is a boolean
6. Assert `summary` is a string ≤ 500 characters
7. Assert `keywords` is a list of 1–20 strings, each ≤ 50 characters
8. Assert `entities` is a list of 0–30 strings, each ≤ 100 characters

If any assertion fails, the step raises a typed error and Step Functions applies the configured retry policy. The raw model response is logged (truncated to 2000 chars) for debugging.

**Lambda 3 must never pass unvalidated model output downstream.**

---

## CSV Output Schema

File path: `output/{file_name_without_extension}_{execution_id}.csv`

The `execution_id` is included in the filename to ensure idempotent, non-colliding output (see Idempotency section below).

| Column         | Type    | Source field            | Serialisation Rule                       |
| -------------- | ------- | ----------------------- | ---------------------------------------- |
| `file_name`    | string  | `metadata.file_name`    | Basename of the source `.txt` file       |
| `execution_id` | string  | `metadata.execution_id` | Step Functions execution ID              |
| `event_time`   | string  | `metadata.event_time`   | ISO 8601 timestamp                       |
| `word_count`   | integer | `features.word_count`   | Integer value                            |
| `category`     | string  | `analysis.category`     | One of the allowed category values       |
| `priority`     | string  | `analysis.priority`     | One of: `low`, `medium`, `high`          |
| `needs_review` | boolean | `analysis.needs_review` | `true` or `false` (lowercase string)     |
| `summary`      | string  | `analysis.summary`      | Plain text, quoted if it contains commas |
| `keywords`     | string  | `analysis.keywords`     | Pipe-separated list (see example below)  |
| `entities`     | string  | `analysis.entities`     | Pipe-separated list (see example below)  |

**Strict constraints:**

- `content.raw_text` is **never** written to the CSV — it does not exist in the payload at this stage anyway
- `content.cleaned_text` is **never** written to the CSV
- Only `metadata` fields and AI-extracted semantic features go into the CSV
- One input file = one CSV row in V1
- The CSV file always includes a header row
- Empty `keywords` or `entities` arrays are serialised as an empty string `""`

**Pipe-separated serialisation example:**

The `keywords` and `entities` columns use `|` as a separator. Because `|` has no special meaning in CSV, it is safe to use without escaping. Example values:

```
keywords column value:  revenue|Q1|expenses|forecast
entities column value:  ACME Corp|John Smith|New York
```

**Example CSV output:**

```
file_name,execution_id,event_time,word_count,category,priority,needs_review,summary,keywords,entities
report_2024_q1.txt,exec-abc123,2024-01-15T10:30:00Z,812,financial_report,high,false,"Quarterly financial report covering Q1 2024 revenue and expenses.",revenue|Q1|expenses|forecast,ACME Corp|John Smith|New York
```

---

## Idempotency

Step Functions may retry Lambda 4 if the step times out or returns a transient error. Without a deterministic output key, a retry could write a duplicate CSV row to a different file, or overwrite a valid file with a partial write.

**V1 strategy: execution_id in the output filename.**

The output S3 key is:

```
output/{file_name_without_extension}_{execution_id}.csv
```

Example: `output/report_2024_q1_exec-abc123.csv`

Because `execution_id` is fixed for the lifetime of a Step Functions execution, retries of Lambda 4 within the same execution will always write to the same S3 key. S3 PutObject is an overwrite operation, so a retry simply overwrites the previous (potentially partial) file with the same content. This is safe and correct.

If a new execution is triggered for the same source file (e.g. the file is re-uploaded), a new `execution_id` is generated, producing a distinct output file. This is intentional in V1 — deduplication across executions is out of scope.

---

## Validation Rules Per Step

### Lambda 1 — load_and_validate_text

| Rule                                | Error if violated       |
| ----------------------------------- | ----------------------- |
| `metadata.key` ends with `.txt`     | `InvalidFileTypeError`  |
| `metadata.key` starts with `input/` | `InvalidKeyPrefixError` |
| File size > 0 bytes                 | `EmptyFileError`        |
| File size ≤ 100 KB (V1 limit)       | `FileTooLargeError`     |
| Content is valid UTF-8              | `EncodingError`         |
| Content is not empty after strip    | `EmptyContentError`     |

### Lambda 2 — preprocess_text

| Rule                                        | Error if violated              |
| ------------------------------------------- | ------------------------------ |
| `content.raw_text` is present and non-empty | `MissingFieldError`            |
| `features.word_count` after cleaning > 0    | `EmptyAfterPreprocessingError` |

### Lambda 3 — analyze_text_with_agent

| Rule                                              | Error if violated            |
| ------------------------------------------------- | ---------------------------- |
| `content.cleaned_text` is present and non-empty   | `MissingFieldError`          |
| Bedrock response is valid JSON                    | `AgentOutputParseError`      |
| Response contains all required fields             | `AgentOutputValidationError` |
| `category` is one of the five allowed enum values | `AgentOutputValidationError` |
| `priority` is one of `low`, `medium`, `high`      | `AgentOutputValidationError` |
| `needs_review` is a boolean                       | `AgentOutputValidationError` |
| `summary` length ≤ 500 chars                      | `AgentOutputValidationError` |
| `keywords` is a list of 1–20 strings              | `AgentOutputValidationError` |
| `entities` is a list of 0–30 strings              | `AgentOutputValidationError` |

### Lambda 4 — save_csv

| Rule                                       | Error if violated   |
| ------------------------------------------ | ------------------- |
| All required CSV fields present in payload | `MissingFieldError` |
| S3 write succeeds                          | `S3WriteError`      |

---

## Error Handling Strategy

All errors are typed exceptions defined in `src/shared/exceptions/`. Lambda handlers catch them and re-raise as structured Step Functions task failures with a `Cause` and `Error` field.

```
PipelineError (base)
├── ValidationError
│   ├── InvalidFileTypeError
│   ├── InvalidKeyPrefixError
│   ├── EmptyFileError
│   ├── FileTooLargeError
│   ├── EncodingError
│   ├── EmptyContentError
│   ├── EmptyAfterPreprocessingError
│   └── MissingFieldError
├── AgentError
│   ├── AgentOutputParseError
│   └── AgentOutputValidationError
└── InfrastructureError
    ├── S3ReadError
    └── S3WriteError
```

Step Functions catches errors by class prefix:

- `ValidationError.*` → terminal failure (no retry, alert)
- `AgentError.*` → retry up to 2 times, then terminal failure
- `InfrastructureError.*` → retry with exponential backoff

---

## Retry Strategy

| Error Class                  | Retry? | Max Attempts | Backoff                   | Notes                                 |
| ---------------------------- | ------ | ------------ | ------------------------- | ------------------------------------- |
| `ValidationError.*`          | No     | 1            | —                         | Input is invalid; retrying won't help |
| `AgentOutputParseError`      | Yes    | 2            | 2s fixed                  | Transient model output issue          |
| `AgentOutputValidationError` | Yes    | 2            | 2s fixed                  | Schema mismatch; may resolve on retry |
| `S3ReadError`                | Yes    | 3            | Exponential (2s base, 2x) | Transient S3 availability             |
| `S3WriteError`               | Yes    | 3            | Exponential (2s base, 2x) | Transient S3 availability             |
| Lambda timeout               | Yes    | 2            | 5s fixed                  | Configured at Step Functions level    |
| Unhandled exception          | No     | 1            | —                         | Fail fast, alert on-call              |

Step Functions retry configuration is defined in the state machine ASL definition, not in Lambda code.

---

## Hexagonal Architecture — Code Organisation

```
src/
├── domain/
│   └── models/
│       ├── pipeline_payload.py     # PipelinePayload dataclass (nested canonical structure)
│       └── analysis_result.py      # AnalysisResult dataclass (AI output schema)
│
├── application/
│   ├── ports/
│   │   ├── storage_port.py         # IStoragePort (read_file, write_file)
│   │   └── agent_port.py           # IAgentPort (extract_features)
│   └── use_cases/
│       ├── load_and_validate.py    # LoadAndValidateUseCase
│       ├── preprocess_text.py      # PreprocessTextUseCase (removes raw_text, populates features)
│       ├── analyze_text.py         # AnalyzeTextUseCase (populates analysis)
│       └── save_csv.py             # SaveCsvUseCase
│
├── infrastructure/
│   ├── s3/
│   │   └── s3_storage_adapter.py   # S3StorageAdapter implements IStoragePort
│   ├── bedrock/
│   │   └── strands_agent_adapter.py # StrandsAgentAdapter implements IAgentPort
│   └── csv/
│       └── csv_writer.py           # CSV serialisation helper
│
└── shared/
    ├── config/
    │   └── settings.py             # Env var loading (bucket names, model ID, etc.)
    ├── exceptions/
    │   └── pipeline_errors.py      # All typed exception classes
    └── utils/
        └── payload_utils.py        # Payload enrichment helpers
```

### Lambda Handlers (thin adapters)

```
lambdas/
├── load_and_validate/
│   └── handler.py   # Parses event → calls LoadAndValidateUseCase → returns enriched payload
├── preprocess/
│   └── handler.py   # Calls PreprocessTextUseCase (removes raw_text, populates features)
├── analyze/
│   └── handler.py   # Calls AnalyzeTextUseCase (populates analysis)
└── save_csv/
    └── handler.py   # Calls SaveCsvUseCase
```

Each handler follows this pattern:

```python
def lambda_handler(event: dict, context) -> dict:
    # 1. Parse/validate incoming event fields
    # 2. Instantiate infrastructure adapters
    # 3. Instantiate use case with injected adapters
    # 4. Execute use case
    # 5. Return enriched payload dict
```

---

## Full File/Folder Structure

```
.
├── lambdas/
│   ├── load_and_validate/handler.py
│   ├── preprocess/handler.py
│   ├── analyze/handler.py
│   └── save_csv/handler.py
│
├── src/
│   ├── domain/
│   │   └── models/
│   │       ├── pipeline_payload.py
│   │       └── analysis_result.py
│   ├── application/
│   │   ├── ports/
│   │   │   ├── storage_port.py
│   │   │   └── agent_port.py
│   │   └── use_cases/
│   │       ├── load_and_validate.py
│   │       ├── preprocess_text.py
│   │       ├── analyze_text.py
│   │       └── save_csv.py
│   ├── infrastructure/
│   │   ├── s3/s3_storage_adapter.py
│   │   ├── bedrock/strands_agent_adapter.py
│   │   └── csv/csv_writer.py
│   └── shared/
│       ├── config/settings.py
│       ├── exceptions/pipeline_errors.py
│       └── utils/payload_utils.py
│
├── tests/
│   ├── unit/
│   │   ├── use_cases/
│   │   │   ├── test_load_and_validate.py
│   │   │   ├── test_preprocess_text.py
│   │   │   ├── test_analyze_text.py
│   │   │   └── test_save_csv.py
│   │   └── infrastructure/
│   │       ├── test_s3_adapter.py
│   │       └── test_strands_adapter.py
│   └── integration/
│       └── test_pipeline_e2e.py    # Cloud integration tests (V2)
│
├── statemachine/
│   └── pipeline.asl.json           # Step Functions ASL definition
│
├── events/
│   └── sample_s3_event.json
│
├── requirements.txt
└── README.md
```

---

## Testing Strategy

### Unit Tests (local, no AWS)

All business logic is tested in isolation using fakes/mocks injected through ports.

**Approach**:

- Use `pytest` with `unittest.mock` or hand-written fakes implementing the port interfaces
- No real S3, no real Bedrock calls
- Each use case is tested independently

**Key test cases per use case**:

| Use Case                 | Test Scenarios                                                                                                                                                                                                                                                                                  |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LoadAndValidateUseCase` | valid `.txt` file; non-`.txt` file raises `InvalidFileTypeError`; empty file raises `EmptyFileError`; file > 100 KB raises `FileTooLargeError`; non-UTF-8 raises `EncodingError`                                                                                                                |
| `PreprocessTextUseCase`  | normal text cleaned correctly; `features.word_count` computed; multiple whitespace collapsed; `content.raw_text` absent from output; preprocessing metrics in `features` not `content`; empty result raises `EmptyAfterPreprocessingError`                                                      |
| `AnalyzeTextUseCase`     | valid agent response parsed correctly and placed under `analysis`; malformed JSON raises `AgentOutputParseError`; missing field raises `AgentOutputValidationError`; invalid enum raises `AgentOutputValidationError`; `priority` value `"normal"` raises `AgentOutputValidationError`          |
| `SaveCsvUseCase`         | CSV row written with correct columns; `analysis.keywords` serialised as pipe-separated; `analysis.entities` serialised as pipe-separated; `content.raw_text` and `content.cleaned_text` not present in CSV; `word_count` sourced from `features.word_count`; output key includes `execution_id` |

**Fake implementations**:

- `FakeStoragePort` — in-memory dict simulating S3 read/write
- `FakeAgentPort` — returns a hardcoded valid `AnalysisResult` or raises on demand

### Integration Tests (cloud, V2 scope)

- Deploy to a staging environment
- Upload a real `.txt` file (≤ 100 KB) to S3 input/
- Assert the CSV appears in S3 output/ with correct content
- Assert Step Functions execution reaches `SUCCEEDED` state
- Parameterised with multiple fixture files (short text, long text, edge cases)

---

## Correctness Properties

- For all valid `.txt` inputs ≤ 100 KB, the pipeline produces exactly one CSV row in `output/`.
- For all inputs, `content.raw_text` is absent from the payload after Lambda 2 completes.
- For all inputs, no step other than Lambda 2 removes any previously set field from the payload.
- For all inputs, `content.raw_text` and `content.cleaned_text` are never present in the CSV output.
- For all inputs, preprocessing metrics (`word_count`, `char_count`, `preprocessing_notes`) are always in `features`, never in `content`.
- For all inputs, all AI-generated fields (`category`, `priority`, `needs_review`, `summary`, `keywords`, `entities`) are always in `analysis`, never in `features`.
- For all agent responses, if any required field is missing or has an invalid type/value, a typed `AgentError` is raised before the payload is enriched.
- For all inputs where `features.word_count > 0` after preprocessing, `analysis.summary` in the CSV is non-empty.
- `analysis.keywords` and `analysis.entities` in the CSV are always pipe-separated strings (never JSON arrays or raw Python list representations).
- `analysis.priority` is always one of `low`, `medium`, `high` — the value `"normal"` is never valid.
- For all executions, the output CSV key includes `metadata.execution_id`, ensuring retries within the same execution are idempotent.

---

## Non-Functional Constraints

| Constraint          | Value                                                               |
| ------------------- | ------------------------------------------------------------------- |
| Max input file size | 100 KB (V1) — constrained by Step Functions 256 KB state size limit |
| Input format        | `.txt` only, UTF-8                                                  |
| Lambda timeout      | 30s (L1, L2, L4), 120s (L3 — Bedrock latency)                       |
| Lambda memory       | 256 MB (L1, L2, L4), 512 MB (L3)                                    |
| Concurrency         | Single-file sequential processing per execution                     |
| Observability       | CloudWatch Logs per Lambda; Step Functions execution history        |
| IAM                 | Least-privilege per Lambda; no wildcard S3 permissions              |
| Cost model          | Pay-per-invocation; no idle cost                                    |

---

## Out of Scope — V1

- SQS queuing or fan-out
- PDF, CSV, or any non-`.txt` input formats
- Database persistence (DynamoDB, RDS, etc.)
- Frontend or API Gateway
- Multi-file batch processing
- Streaming or chunked processing for large files
- Intermediate S3 artifacts between pipeline steps
- Human-in-the-loop review workflow
- Alerting / SNS notifications on failure
- CI/CD pipeline definition
- Infrastructure-as-Code (CDK / Terraform / SAM) — separate concern
- Multi-region deployment
- Fine-tuned or custom Bedrock models
- Cross-execution deduplication (same source file uploaded twice)
