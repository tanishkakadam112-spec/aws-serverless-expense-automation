# AWS Serverless Expense Claim Automation

An original, event-driven serverless application on AWS built with **AWS SAM / CloudFormation** and **Python 3.12**. It ingests expense claims from both a **REST API** and **S3 CSV batch uploads**, buffers them through **SQS** (with a Dead-Letter Queue), applies automated policy rules in a worker Lambda, stores results in **DynamoDB**, sends alerts and scheduled daily digests via **SNS**, and monitors health with **CloudWatch Alarms**.

![Architecture Diagram](docs/architecture.svg)

## AWS Services Used

- **Amazon API Gateway** — REST API (`/expenses`, `/expenses/{claimId}`)
- **AWS Lambda (Python 3.12)** — Four focused functions (`api`, `s3-ingest`, `worker`, `daily-summary`)
- **Amazon S3** — Encrypted upload bucket triggering ingestion on `uploads/*.csv`
- **Amazon SQS + DLQ** — Asynchronous buffering with partial batch failure handling and `maxReceiveCount: 3`
- **Amazon DynamoDB** — On-demand, encrypted claims table with point-in-time recovery
- **Amazon EventBridge** — Scheduled daily summary rule (`cron(0 9 * * ? *)`)
- **Amazon SNS** — Review notifications (`NEEDS_REVIEW`), daily digests, and alarm notifications
- **AWS Secrets Manager** — Generated integration API key secret metadata (no hardcoded credentials)
- **Amazon CloudWatch Alarms** — DLQ message depth and worker Lambda error alarms

## Project Structure

```text
.
├── docs/
│   ├── architecture.mmd          # Mermaid source diagram
│   ├── architecture.svg          # Rendered architecture SVG
│   └── screenshots/
│       └── README.md             # Checklist for your own AWS Console screenshots
├── infra/
│   └── template.yaml             # AWS SAM / CloudFormation stack template
├── samples/
│   └── expense_claims.csv        # Sample CSV batch upload file
├── src/
│   ├── common/
│   │   ├── responses.py          # API Gateway JSON & Decimal helpers
│   │   └── validation.py         # Claim validation & policy evaluation
│   ├── api_handler.py            # REST CRUD handler (POST/GET/DELETE)
│   ├── s3_ingest_handler.py      # S3 CSV batch parser & SQS producer
│   ├── worker_handler.py         # SQS consumer, policy engine & SNS alerts
│   └── summary_handler.py        # EventBridge daily digest publisher
├── tests/
│   └── test_expense_pipeline.py  # Unit tests (no AWS credentials required)
├── LICENSE
└── README.md
```

## Policy Rules

| Rule | Result |
| --- | --- |
| `amount >= 1000.00` (any category) | `NEEDS_REVIEW` + SNS alert |
| `category == Equipment` and `amount >= 500.00` | `NEEDS_REVIEW` + SNS alert |
| All other valid claims | `AUTO_APPROVED` |

## Run Unit Tests Locally

No AWS credentials are required — tests use lightweight in-memory fakes for DynamoDB, S3, SQS, and SNS:

```bash
python -m unittest discover -s tests -v
```

On Windows PowerShell with the Python launcher:

```powershell
py -m unittest discover -s tests -v
```

## Deploy to AWS

Prerequisites: AWS CLI configured (`aws configure`) and AWS SAM CLI installed.

```bash
sam build --template-file infra/template.yaml
sam deploy --guided
```

Optional parameter:
- `AlertEmail` — Enter your email address to subscribe to SNS alerts (confirm the subscription email from AWS).

## Test After Deployment

1. **Create a claim via API Gateway:**

```bash
curl -X POST "$API_ENDPOINT/expenses" \
  -H "Content-Type: application/json" \
  -d '{
    "claim_id": "EXP-2001",
    "employee_name": "Priya Menon",
    "department": "Engineering",
    "category": "Equipment",
    "amount": 1250.00,
    "currency": "USD",
    "description": "Ergonomic monitor arm and dock"
  }'
```

2. **Upload a CSV batch to S3:**

```bash
aws s3 cp samples/expense_claims.csv "s3://$UPLOADS_BUCKET/uploads/expense_claims.csv"
```

3. **List processed claims:**

```bash
curl "$API_ENDPOINT/expenses"
curl "$API_ENDPOINT/expenses?status=NEEDS_REVIEW"
```

4. **Capture your own screenshots:** Follow [docs/screenshots/README.md](docs/screenshots/README.md).

## Cleanup

To avoid ongoing charges, delete the stack after testing (empty the S3 bucket first):

```bash
aws s3 rm "s3://$UPLOADS_BUCKET" --recursive
sam delete --stack-name <your-stack-name>
```
