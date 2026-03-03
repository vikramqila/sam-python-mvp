# sam-python-mvp.

> **API Gateway → Producer Lambda → SQS → Consumer Lambda**
> Built with AWS SAM · Python 3.12 · Graviton2 (arm64) · Optimised for low cold starts

---

## Architecture

```
Client
  │
  │ POST /send  (HTTP API Gateway v2)
  ▼
ProducerFunction  (Lambda · 1024 MB · arm64)
  │
  │ SendMessage
  ▼
MessageQueue  (SQS Standard)
  │
  │ Trigger (batch size 10)
  ▼
ConsumerFunction  (Lambda · 1024 MB · arm64)
  │
  └─── [on failure] → DeadLetterQueue (SQS)
```

## Cold Start Strategy

| Technique | Why |
|---|---|
| **1024 MB RAM** | More vCPU share → faster module import / init |
| **arm64 (Graviton2)** | ~20% better price-perf for Python |
| **Python 3.12** | Fastest Python runtime on Lambda |
| **ReportBatchItemFailures** | Avoids full-batch retries on SQS |
| **Provisioned Concurrency** | Optional (see `template.yaml`) — eliminates cold starts entirely |

---

## Prerequisites

- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) ≥ 1.100
- [Docker](https://www.docker.com/products/docker-desktop/) (for `sam local invoke`)
- AWS credentials configured (`aws configure` or environment variables)
- Python 3.12

---

## Quick Start

### 1 · Validate & Build

```bash
make validate   # lint the SAM template
make build      # sam build --parallel --cached
```

Or directly:

```bash
sam validate --lint
sam build --parallel --cached
```

### 2 · Deploy to AWS

```bash
make deploy ENV=dev
```

This runs `sam deploy` with the defaults in `samconfig.toml`. On first deploy SAM creates an S3 bucket for artifacts automatically (`resolve_s3 = true`).

Outputs after deploy:

| Output | Description |
|---|---|
| `ApiEndpoint` | HTTP endpoint to POST to |
| `QueueUrl` | SQS Queue URL |
| `DeadLetterQueueUrl` | DLQ URL |

### 3 · Send a Test Message

```bash
# Replace <ApiEndpoint> with the value from stack outputs
curl -X POST <ApiEndpoint> \
  -H "Content-Type: application/json" \
  -d '{"message": "hello world", "priority": "high"}'
```

Expected response (`202 Accepted`):

```json
{
  "status": "accepted",
  "messageId": "550e8400-e29b-41d4-a716-446655440000",
  "sqsMessageId": "abcd1234-..."
}
```

### 4 · Tail Lambda Logs

```bash
make logs-producer   # tail ProducerFunction logs
make logs-consumer   # tail ConsumerFunction logs
```

---

## Local Development

### Test Producer locally (no AWS needed)

```bash
make invoke-local
```

This invokes `ProducerFunction` using the sample payload in `events/sample_request.json`. Requires Docker.

> **Note:** Local invocation will fail at the SQS send step unless you have [LocalStack](https://localstack.cloud/) running. Update `events/local_env.json` → `QUEUE_URL` to point to your LocalStack endpoint.

### LocalStack quick setup

```bash
pip install localstack awscli-local
localstack start -d
awslocal sqs create-queue --queue-name sam-mvp-queue-dev
```

Then update `events/local_env.json`:

```json
{
  "ProducerFunction": {
    "QUEUE_URL": "http://localhost:4566/000000000000/sam-mvp-queue-dev"
  }
}
```

---

## Project Structure

```
sam-python-mvp/
├── template.yaml               # SAM / CloudFormation template
├── samconfig.toml              # Deploy defaults
├── Makefile                    # Convenience targets
├── README.md
├── events/
│   ├── sample_request.json     # API GW HTTP v2 payload for local invoke
│   └── local_env.json          # Env vars for local invoke
├── producer_lambda/
│   ├── app.py                  # HTTP request → SQS
│   └── requirements.txt
└── consumer_lambda/
    ├── app.py                  # SQS records → process
    └── requirements.txt
```

---

## Makefile Targets

| Target | Description |
|---|---|
| `make validate` | Lint the SAM template |
| `make build` | Build Lambda packages |
| `make deploy` | Build + deploy to AWS |
| `make deploy-ci` | Deploy without confirmation prompt |
| `make logs-producer` | Tail Producer logs |
| `make logs-consumer` | Tail Consumer logs |
| `make invoke-local` | Local invoke with sample payload |
| `make sync` | Live hot-reload code changes |
| `make delete` | Delete the CloudFormation stack |

Override defaults: `make deploy ENV=prod REGION=eu-west-1`

---

## Enabling Provisioned Concurrency

To completely eliminate cold starts, uncomment in `template.yaml` under `Globals.Function`:

```yaml
AutoPublishAlias: live
ProvisionedConcurrencyConfig:
  ProvisionedConcurrentExecutions: 2
```

> **Cost note:** Provisioned Concurrency incurs charges even when idle. Use only if latency SLAs require it.

---

## Extending the Consumer

Add your business logic in `consumer_lambda/app.py` inside `_process_record()`:

```python
def _process_record(record):
    body = json.loads(record["body"])
    payload = body["payload"]

    # examples:
    # dynamodb.put_item(...)
    # requests.post("https://api.example.com/...", json=payload)
    # sns.publish(...)
```

Any unhandled exception will report that record as a batch item failure → SQS retries it up to 3 times → then routes to the DLQ.
