import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app
from src.admin import store
from src.anonymization.engine import anonymize
from src.core import config
from src.core.schema import Plan
from src.jobs import queue
from src.quality.report import report


class Processing(unittest.TestCase):
    def test_rules(self):
        plan = Plan(
            columns=[
                {"name": action, "type": "text", "action": action}
                for action in [
                    "token",
                    "partial",
                    "suppress",
                    "year",
                    "bucket",
                    "shuffle",
                ]
            ]
        )
        data = [
            ["abc", "123456", "xyz", "2024-02-29", "-1", "first"],
            ["abc", "123", "abc", "31.12.1999", "20", "second"],
            [""] * 6,
        ]
        a, b, c = anonymize(plan, data)
        self.assertEqual(a[1:5], ["***56", "", "2024", "-10…-1"])
        self.assertEqual(b[1:5], ["***", "", "1999", "20…29"])
        self.assertEqual(a[0], b[0])
        self.assertNotEqual(a[0], anonymize(plan, data)[0][0])
        self.assertCountEqual([a[5], b[5]], ["first", "second"])
        self.assertEqual(c, [""] * 6)

    def test_invalid_dates_and_numbers(self):
        for action, value in [("year", "2023-02-29"), ("bucket", "secret")]:
            p = Plan(columns=[{"type": "text", "action": action, "name": "x"}])
            with self.assertRaises(HTTPException) as result:
                anonymize(p, [[value]])
            self.assertNotIn(value, result.exception.detail)

    def test_rank_comparison(self):
        p = Plan(columns=[{"name": "city", "type": "city", "action": "mask"}])
        source = [["Sensitive"], ["Sensitive"], ["A"], ["B"], [""]]
        data = report(p.columns, anonymize(p, source), source)
        self.assertNotIn("Sensitive", json.dumps(data))
        dist = data[0]["distribution"]
        self.assertEqual(dist["before"], [2, 1, 1])
        self.assertEqual(dist["after"], [4, 0, 0])
        self.assertEqual(dist["distance"], 50)

    def test_bins(self):
        p = Plan(
            columns=[{"name": "age", "type": "integer", "action": "bucket", "width": 5}]
        )
        source = [["-3"], ["0"], ["9"], ["8"], [""]]
        d = report(p.columns, anonymize(p, source), source)[0]["distribution"]
        self.assertEqual(d["labels"], ["-5…-1", "0…4", "5…9"])
        self.assertEqual(d["before"], [1, 1, 2])
        self.assertEqual(d["distance"], 0)
        empty = report(p.columns, [[""]], [[""]])[0]["distribution"]
        self.assertIsNone(empty["distance"])
        self.assertEqual(empty["labels"], [])

    def test_rare_values(self):
        p = Plan(columns=[{"name": "id", "type": "id"}])
        result = report(p.columns, [[i] for i in range(100000)])[0]
        self.assertEqual(result["after"]["top_percent"], 0.001)
        self.assertEqual(sum(result["distribution"]["after"]), 100000)


class Jobs(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "DB", Path(temp) / "jobs.db"))
        self.enterContext(patch.object(config, "PASSWORD", ""))
        self.client = TestClient(app, headers={"X-App": "synth"})
        self.plan = {
            "columns": [{"type": "integer", "name": "age", "action": "bucket"}],
            "rows": 40,
        }

    def tearDown(self):
        self.wait()
        self.client.post("/api/logout")

    def wait(self):
        queue.pool.submit(lambda: None).result(timeout=5)

    def start(self):
        response = self.client.post("/api/jobs", json=self.plan)
        self.assertEqual(response.status_code, 202)
        return "/api/jobs/" + response.json()["id"]

    def test_generation_isolation(self):
        path = self.start()
        self.wait()
        self.assertEqual(self.client.get(path).json()["progress"], 100)
        self.assertEqual(len(self.client.get(path + "/result").json()["rows"]), 40)
        other = TestClient(app, headers={"X-App": "synth"})
        self.assertEqual(other.get(path + "/result").status_code, 404)
        self.assertEqual(other.post(path + "/cancel").status_code, 404)
        self.assertEqual(other.get("/api/jobs").json(), [])
        self.client.post("/api/logout")
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_upload_and_error(self):
        for data, status in [(b"age\n22\n", "done"), (b"age\nprivate\n", "failed")]:
            job = self.client.post(
                "/api/jobs",
                data={"plan": json.dumps(self.plan)},
                files={"file": ("a.csv", data)},
            ).json()
            path = "/api/jobs/" + job["id"]
            self.wait()
            state = self.client.get(path).json()
            self.assertEqual(state["status"], status)
            self.assertNotIn("private", str(state))
            if status == "done":
                self.assertEqual(
                    self.client.get(path + "/result").json()["rows"], [["20…29"]]
                )
            else:
                self.assertEqual(self.client.get(path + "/result").status_code, 409)

    def test_cancel_and_limit(self):
        gate = Event()
        queue.pool.submit(gate.wait, 5)
        try:
            paths = [self.start() for _ in range(4)]
            self.assertEqual(
                self.client.post("/api/jobs", json=self.plan).status_code, 429
            )
            for path in paths:
                self.client.post(path + "/cancel")
        finally:
            gate.set()
        self.wait()
        self.assertEqual(self.client.get(paths[0]).json()["status"], "cancelled")
        self.assertEqual(self.client.get("/api/history").json()[0]["status"], 499)

    def test_expire(self):
        path = self.start()
        self.wait()
        with patch("src.jobs.queue.time", return_value=10**11):
            queue.sweep()
        self.assertEqual(self.client.get(path).status_code, 404)
