import json
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app
from src.admin import store
from src.core import config
from src.core.schema import Plan
from src.generation.distributions import sample
from src.jobs.processing import process
from src.privacy.detection import identify, inspect_column


class Detection(unittest.TestCase):
    def test_format_and_checksums(self):
        for example, kind in [
            ("7707083893", "inn"),
            ("500100732259", "inn"),
            ("112-233-445 95", "snils"),
            ("45 12 123456", "passport"),
            ("4512 123456", "passport"),
            ("4111 1111 1111 1111", "card"),
            ("+7 (900) 000-00-01", "phone"),
        ]:
            with self.subTest(kind=kind):
                c, assessment = inspect_column("field", [example, ""])
                self.assertEqual(c.type, kind)
                self.assertTrue(assessment["direct"])
                self.assertFalse(assessment["eligible"])
                self.assertNotIn(example, json.dumps(assessment))
                self.assertEqual(assessment["matches"], 1)
        for value in [
            "7707083894",
            "500100732258",
            "112-233-445 94",
            "4111 1111 1111 1112",
            "0000000000",
            "",
        ]:
            self.assertIsNone(identify(value))

    def test_recommendations(self):
        for header, kind, action in [
            ("СНИЛС", "snils", "token"),
            ("ИНН", "inn", "token"),
            ("Номер карты", "card", "suppress"),
            ("Паспорт РФ", "passport", "suppress"),
            ("email", "email", "replace"),
        ]:
            c, assessment = inspect_column(header, ["invalid"])
            self.assertEqual((c.type, c.action), (kind, action))
            self.assertEqual(assessment["matches"], 0)
            self.assertTrue(assessment["header"])
            self.assertTrue(assessment["reason"])
        self.assertEqual(inspect_column("birth_date", ["not a date"])[0].action, "hash")
        self.assertEqual(inspect_column("Возраст", ["21", "23"])[0].action, "bucket")

    def test_mixed_and_late_values(self):
        _, assessment = inspect_column(
            "описание", ["обычная запись"] * 250 + ["Карта 4111 1111 1111 1111"]
        )
        self.assertFalse(assessment["eligible"])
        self.assertEqual(assessment["action"], "suppress")
        self.assertEqual(assessment["signals"]["card"], 1)
        self.assertFalse(inspect_column("номер", ["4512123456"])[1]["eligible"])


class Synthesis(unittest.TestCase):
    def test_sampling_bounds(self):
        vals = ["a", "a", "a", "b", "c", "c", ""]
        for n in [1, 3, 7, 10, 140, 1000]:
            result = sample(vals, n, random.Random(42))
            self.assertEqual(len(result), n)
            for value, count in Counter(vals).items():
                self.assertLess(abs(result.count(value) - n * count / len(vals)), 1)

    def test_frequency_and_reproducibility(self):
        source = [
            ["20", "X", "a@example.org"],
            ["20", "Y", "b@example.org"],
            ["", "X", ""],
            ["30", "X", "c@example.org"],
        ]
        p = Plan(
            rows=400,
            distribution_fields=["age", "region"],
            columns=[
                {"name": "age", "type": "integer"},
                {"name": "region", "type": "text"},
                {"name": "mail", "type": "email"},
            ],
        )
        rows, extra = process(p, source)
        self.assertEqual(Counter(row[0] for row in rows), {20: 200, 30: 100, "": 100})
        self.assertEqual(Counter(row[1] for row in rows), {"X": 300, "Y": 100})
        self.assertEqual(sum(not row[2] for row in rows), 100)
        self.assertFalse(any(row[2] == "a@example.org" for row in rows))
        self.assertEqual(extra["report"][0]["distribution"]["distance"], 0)
        self.assertEqual(process(p, source)[0], rows)
        self.assertNotEqual(process(p.model_copy(update={"seed": 7}), source)[0], rows)

    def test_cannot_opt_in_identifier(self):
        p = Plan(distribution_fields=["x"], columns=[{"name": "x", "type": "text"}])
        for source in [
            None,
            [["4111111111111111"]],
            [["a@example.org"]],
            [["1234567890"]],
        ]:
            with self.assertRaises(HTTPException):
                process(p, source)

    def test_upload_api(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "DB", Path(temp) / "test.db"))
        self.enterContext(patch.object(config, "PASSWORD", ""))
        client = TestClient(app, headers={"X-App": "synth"})
        file = {
            "file": ("a.csv", b"city,card\nA,4111111111111111\nB,4111111111111111\n")
        }
        schema = client.post("/api/analyze", files=file).json()
        plan = {
            "rows": 10,
            "columns": schema["columns"],
            "distribution_fields": ["city"],
        }
        result = client.post(
            "/api/run",
            data={"plan": json.dumps(plan), "with_report": "true"},
            files=file,
        )
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("4111111111111111", result.text)
        self.assertEqual(Counter(r[0] for r in result.json()["rows"]), {"A": 5, "B": 5})
        self.assertTrue(
            all(r[1].startswith("TEST-CARD-") for r in result.json()["rows"])
        )


class Risk(unittest.TestCase):
    def setUp(self):
        self.data = [["21", "A"], ["23", "A"], ["25", "A"], ["30", "B"]]
        self.columns = [
            {"name": "age", "type": "integer", "action": "bucket"},
            {"name": "city", "type": "city", "action": "keep"},
        ]

    def plan(self, enforce=False, k=3):
        return Plan(
            columns=self.columns,
            privacy={"fields": ["age", "city"], "k": k, "enforce": enforce},
        )

    def test_assess(self):
        rows, extra = process(self.plan(), self.data)
        self.assertEqual(len(rows), 4)
        r = extra["privacy"]
        self.assertEqual(r["before"]["singletons"], 4)
        self.assertEqual(r["after"]["singletons"], 1)
        self.assertEqual(r["after"]["mean_risk"], 50)
        self.assertEqual(r["after"]["below_percent"], 25)
        self.assertFalse(r["after"]["satisfied"])
        self.assertEqual(r["dropped"], 0)

    def test_enforce(self):
        rows, extra = process(self.plan(True), self.data)
        self.assertEqual(rows, [["20…29", "A"]] * 3)
        risk = extra["privacy"]
        self.assertEqual(risk["dropped"], 1)
        self.assertEqual(risk["after"]["minimum"], 3)
        self.assertEqual(risk["after"]["max_risk"], 33.333)
        self.assertTrue(risk["after"]["satisfied"])
        self.assertEqual(sum(extra["report"][0]["distribution"]["after"]), 3)

    def test_refuse_empty_or_invalid(self):
        with self.assertRaises(HTTPException):
            process(self.plan(True, 5), self.data)
        for fields in [[], ["absent"], ["age", "age"]]:
            with self.assertRaises(ValueError):
                Plan(columns=self.columns, privacy={"fields": fields})

    def test_missing_is_grouped(self):
        p = Plan(columns=self.columns, privacy={"fields": ["city"], "k": 2})
        _, extra = process(p, [["34", ""], ["23", ""]])
        self.assertTrue(extra["privacy"]["after"]["satisfied"])
