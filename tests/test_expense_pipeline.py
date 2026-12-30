"""Unit tests for the AWS serverless expense claim automation pipeline."""

from __future__ import annotations

from decimal import Decimal
import io
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import api_handler
from common.validation import evaluate_policy, validate_claim
import s3_ingest_handler
import summary_handler
import worker_handler


class FakeDynamoTable:
    def __init__(self, initial_items: list[dict] | None = None) -> None:
        self.items: dict[str, dict] = {}
        for item in initial_items or []:
            self.items[item["claim_id"]] = dict(item)

    def put_item(self, Item: dict) -> None:  # noqa: N803
        self.items[Item["claim_id"]] = dict(Item)

    def get_item(self, Key: dict) -> dict:  # noqa: N803
        item = self.items.get(Key["claim_id"])
        return {"Item": dict(item)} if item else {}

    def delete_item(self, Key: dict) -> None:  # noqa: N803
        self.items.pop(Key["claim_id"], None)

    def scan(self) -> dict:
        return {"Items": [dict(v) for v in self.items.values()]}


class FakeSqsClient:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def send_message(self, QueueUrl: str, MessageBody: str) -> dict:  # noqa: N803
        self.messages.append({"queue_url": QueueUrl, "body": json.loads(MessageBody)})
        return {"MessageId": f"msg-{len(self.messages)}"}


class FakeSnsClient:
    def __init__(self) -> None:
        self.published: list[dict] = []

    def publish(self, TopicArn: str, Subject: str, Message: str) -> dict:  # noqa: N803
        entry = {"topic_arn": TopicArn, "subject": Subject, "message": Message}
        self.published.append(entry)
        return {"MessageId": f"sns-{len(self.published)}"}


class FakeS3Client:
    def __init__(self, objects: dict[tuple[str, str], bytes]) -> None:
        self.objects = objects

    def get_object(self, Bucket: str, Key: str) -> dict:  # noqa: N803
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


class TestValidationAndPolicy(unittest.TestCase):
    def test_validate_claim_normalizes_fields(self) -> None:
        claim = validate_claim(
            {
                "claim_id": " exp-101 ",
                "employee_name": " Anika Rao ",
                "department": "Engineering",
                "category": "Software",
                "amount": "249.5",
                "currency": "usd",
                "submitted_date": "2026-12-30",
                "description": "IDE renewal",
            }
        )
        self.assertEqual(claim["claim_id"], "EXP-101")
        self.assertEqual(claim["currency"], "USD")
        self.assertEqual(claim["amount"], Decimal("249.50"))

    def test_validate_claim_rejects_bad_category(self) -> None:
        with self.assertRaises(ValueError):
            validate_claim(
                {
                    "claim_id": "EXP-102",
                    "employee_name": "Anika Rao",
                    "department": "Ops",
                    "category": "InvalidCat",
                    "amount": "10.00",
                }
            )

    def test_validate_claim_rejects_negative_amount(self) -> None:
        with self.assertRaises(ValueError):
            validate_claim(
                {
                    "claim_id": "EXP-103",
                    "employee_name": "Anika Rao",
                    "department": "Ops",
                    "category": "Meals",
                    "amount": "-5.00",
                }
            )

    def test_policy_rules(self) -> None:
        status_low, _ = evaluate_policy(
            {"amount": Decimal("120.00"), "currency": "USD", "category": "Software"}
        )
        status_high, _ = evaluate_policy(
            {"amount": Decimal("1000.00"), "currency": "USD", "category": "Travel"}
        )
        status_eq, _ = evaluate_policy(
            {"amount": Decimal("650.00"), "currency": "USD", "category": "Equipment"}
        )
        self.assertEqual(status_low, "AUTO_APPROVED")
        self.assertEqual(status_high, "NEEDS_REVIEW")
        self.assertEqual(status_eq, "NEEDS_REVIEW")


class TestHandlers(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["QUEUE_URL"] = "https://sqs.example.com/123456/expense-queue"
        os.environ["TABLE_NAME"] = "expense-claims"
        os.environ["SNS_TOPIC_ARN"] = "arn:aws:sns:us-east-1:123456:expense-alerts"

    def test_api_post_get_delete_lifecycle(self) -> None:
        table = FakeDynamoTable()
        sqs = FakeSqsClient()

        post_res = api_handler.lambda_handler(
            {
                "httpMethod": "POST",
                "body": json.dumps(
                    {
                        "claim_id": "EXP-500",
                        "employee_name": "Vikram Sen",
                        "department": "Sales",
                        "category": "Travel",
                        "amount": 320.25,
                        "currency": "USD",
                        "description": "Airport shuttle and rail pass",
                    }
                ),
            },
            table=table,
            sqs=sqs,
        )
        self.assertEqual(post_res["statusCode"], 202)
        self.assertEqual(len(sqs.messages), 1)
        self.assertIn("EXP-500", table.items)

        get_one = api_handler.lambda_handler(
            {"httpMethod": "GET", "pathParameters": {"claimId": "exp-500"}},
            table=table,
            sqs=sqs,
        )
        self.assertEqual(get_one["statusCode"], 200)
        self.assertEqual(json.loads(get_one["body"])["claim"]["status"], "PENDING")

        list_res = api_handler.lambda_handler(
            {"httpMethod": "GET", "queryStringParameters": {"status": "PENDING"}},
            table=table,
            sqs=sqs,
        )
        self.assertEqual(json.loads(list_res["body"])["count"], 1)

        del_res = api_handler.lambda_handler(
            {"httpMethod": "DELETE", "pathParameters": {"claimId": "EXP-500"}},
            table=table,
            sqs=sqs,
        )
        self.assertEqual(del_res["statusCode"], 200)

        missing = api_handler.lambda_handler(
            {"httpMethod": "GET", "pathParameters": {"claimId": "EXP-500"}},
            table=table,
            sqs=sqs,
        )
        self.assertEqual(missing["statusCode"], 404)

    def test_api_rejects_invalid_json_and_methods(self) -> None:
        bad_json = api_handler.lambda_handler(
            {"httpMethod": "POST", "body": "{not-json"},
            table=FakeDynamoTable(),
            sqs=FakeSqsClient(),
        )
        self.assertEqual(bad_json["statusCode"], 400)

        bad_method = api_handler.lambda_handler(
            {"httpMethod": "PATCH"},
            table=FakeDynamoTable(),
            sqs=FakeSqsClient(),
        )
        self.assertEqual(bad_method["statusCode"], 405)

    def test_s3_ingest_queues_valid_rows_and_reports_errors(self) -> None:
        sample_csv = (ROOT / "samples" / "expense_claims.csv").read_bytes()
        mixed_csv = sample_csv + b"EXP-BAD,Nobody,Ops,Unknown,-10,USD,2026-12-30,Bad row\n"

        s3 = FakeS3Client({("demo-bucket", "uploads/batch.csv"): mixed_csv})
        sqs = FakeSqsClient()

        res = s3_ingest_handler.lambda_handler(
            {
                "Records": [
                    {
                        "s3": {
                            "bucket": {"name": "demo-bucket"},
                            "object": {"key": "uploads/batch.csv"},
                        }
                    }
                ]
            },
            s3=s3,
            sqs=sqs,
        )
        self.assertEqual(res["statusCode"], 200)
        self.assertEqual(res["queued_count"], 5)
        self.assertEqual(res["error_count"], 1)
        self.assertEqual(len(sqs.messages), 5)

    def test_worker_processes_batch_and_reports_partial_failure(self) -> None:
        table = FakeDynamoTable()
        sns = FakeSnsClient()

        event = {
            "Records": [
                {
                    "messageId": "m-1",
                    "body": json.dumps(
                        {
                            "claim_id": "EXP-701",
                            "employee_name": "Neha Kapoor",
                            "department": "Engineering",
                            "category": "Meals",
                            "amount": "45.00",
                            "currency": "USD",
                        }
                    ),
                },
                {
                    "messageId": "m-2",
                    "body": json.dumps(
                        {
                            "claim_id": "EXP-702",
                            "employee_name": "Arjun Mehta",
                            "department": "Finance",
                            "category": "Equipment",
                            "amount": "1500.00",
                            "currency": "USD",
                        }
                    ),
                },
                {"messageId": "m-3", "body": "{corrupted-json"},
            ]
        }

        res = worker_handler.lambda_handler(event, table=table, sns=sns)
        self.assertEqual(res["processed"], 2)
        self.assertEqual(res["batchItemFailures"], [{"itemIdentifier": "m-3"}])
        self.assertEqual(table.items["EXP-701"]["status"], "AUTO_APPROVED")
        self.assertEqual(table.items["EXP-702"]["status"], "NEEDS_REVIEW")
        self.assertEqual(len(sns.published), 1)
        self.assertIn("EXP-702", sns.published[0]["subject"])

    def test_daily_summary_publishes_digest(self) -> None:
        table = FakeDynamoTable(
            [
                {"claim_id": "EXP-1", "status": "AUTO_APPROVED", "amount": Decimal("100.00")},
                {"claim_id": "EXP-2", "status": "AUTO_APPROVED", "amount": Decimal("50.25")},
                {"claim_id": "EXP-3", "status": "NEEDS_REVIEW", "amount": Decimal("1200.00")},
            ]
        )
        sns = FakeSnsClient()

        res = summary_handler.lambda_handler({}, table=table, sns=sns)
        self.assertEqual(res["statusCode"], 200)
        self.assertEqual(res["summary"]["total_claims"], 3)
        self.assertEqual(res["summary"]["grand_total"], "1350.25")
        self.assertEqual(len(sns.published), 1)
        self.assertIn("NEEDS_REVIEW: 1 claim(s), total 1200.00", sns.published[0]["message"])


class TestTemplateStructure(unittest.TestCase):
    def test_template_contains_expected_resources(self) -> None:
        template_text = (ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
        expected_tokens = [
            "AWS::Serverless-2016-10-31",
            "AWS::DynamoDB::Table",
            "AWS::SQS::Queue",
            "AWS::S3::Bucket",
            "AWS::SNS::Topic",
            "AWS::SecretsManager::Secret",
            "AWS::Serverless::Api",
            "AWS::CloudWatch::Alarm",
            "ReportBatchItemFailures",
            "cron(0 9 * * ? *)",
        ]
        for token in expected_tokens:
            self.assertIn(token, template_text)

    def test_architecture_assets_exist(self) -> None:
        self.assertTrue((ROOT / "docs" / "architecture.mmd").exists())
        svg = (ROOT / "docs" / "architecture.svg").read_text(encoding="utf-8")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)


if __name__ == "__main__":
    unittest.main()
