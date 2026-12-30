# Screenshots Checklist

After deploying `infra/template.yaml` into **your own** AWS account, capture screenshots of your deployed resources and save them in this folder:

1. `01-cloudformation-stack.png` — CloudFormation stack showing `CREATE_COMPLETE` and outputs.
2. `02-api-gateway-post.png` — `POST /expenses` test returning `202 Accepted`.
3. `03-api-gateway-get.png` — `GET /expenses` test returning processed claims.
4. `04-s3-csv-upload.png` — `samples/expense_claims.csv` uploaded under `uploads/`.
5. `05-lambda-functions.png` — All four Lambda functions (`api`, `s3-ingest`, `worker`, `daily-summary`).
6. `06-sqs-queues.png` — Processing queue and dead-letter queue (`dlq`).
7. `07-dynamodb-items.png` — Processed records in `ExpenseClaimsTable` showing `AUTO_APPROVED` and `NEEDS_REVIEW`.
8. `08-sns-topic.png` — SNS alerts topic and subscription confirmation.
9. `09-eventbridge-schedule.png` — Daily summary rule (`cron(0 9 * * ? *)`).
10. `10-cloudwatch-alarms.png` — DLQ depth and worker error alarms in `OK` state.
11. `11-secrets-manager.png` — Generated secret metadata (do **not** expose secret values).
