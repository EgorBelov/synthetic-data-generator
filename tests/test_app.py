import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl
from fastapi.testclient import TestClient

from app import app
from src.admin import store
from src.anonymization.engine import anonymize
from src.api.routes import WEB
from src.core import config
from src.core.schema import Plan
from src.generation.engine import generate_rows
from src.llm.planner import assistant


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(store, "DB", Path(temp.name) / "test.db"))
        self.client = TestClient(app, headers={"X-App": "synth"})
        self.client.post("/login", data={"password": config.PASSWORD})

    def test_seed(self):
        plan = Plan(
            rows=100,
            columns=[{"name": "age", "type": "integer", "low": 18, "high": 40}],
        )
        rows = generate_rows(plan)
        self.assertEqual(rows, generate_rows(plan))
        self.assertTrue(all(18 <= row[0] <= 40 for row in rows))

    def test_rules(self):
        columns = [
            {"name": a, "type": "email", "action": a}
            for a in ["mask", "hash", "replace", "keep"]
        ]
        plan = Plan(columns=columns)
        rows = anonymize(plan, [["abc"] * 4] * 2 + [[""] * 4])
        self.assertEqual(rows[0], rows[1])
        self.assertEqual(rows[2], [""] * 4)
        self.assertEqual(rows[0][0], "***")
        self.assertEqual(len(rows[0][1]), 64)
        self.assertNotEqual(rows[0][2], "abc")
        self.assertEqual(rows[0][3], "abc")

    def test_file(self):
        files = {
            "file": ("a.csv", "почта;возраст\na@example.org;25\n".encode("cp1251"))
        }
        result = self.client.post("/api/analyze", files=files).json()
        self.assertEqual([x["type"] for x in result["columns"]], ["email", "integer"])
        plan = Plan(columns=result["columns"])
        response = self.client.post(
            "/api/run", data={"plan": plan.model_dump_json()}, files=files
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("a@example.org", response.text)

    def test_excel(self):
        binary = self.client.post("/api/xlsx", json=[["name"], ["=1+1"]]).content
        book = openpyxl.load_workbook(io.BytesIO(binary))
        self.assertEqual(book.active["A2"].data_type, "s")
        data = self.client.post(
            "/api/analyze", files={"file": ("a.xlsx", binary)}
        ).json()
        self.assertEqual(data["sample"], [["=1+1"]])

    def test_bad_plan(self):
        with self.assertRaises(ValueError):
            Plan(columns=[{"name": "x", "type": "id"}] * 2)

    @patch.object(config, "PASSWORD", "test")
    def test_auth(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/config").status_code, 401)
        self.assertEqual(
            self.client.post("/login", data={"password": "bad"}).status_code, 401
        )
        self.client.post("/login", data={"password": "test"})
        self.assertEqual(self.client.get("/api/config").status_code, 200)

    @patch.object(config, "KEY", "test")
    @patch("src.llm.client.httpx.Client")
    def test_ai(self, client):
        call = client.return_value.__enter__.return_value.post
        call.return_value.raise_for_status.return_value.json.side_effect = [
            {
                "choices": [
                    {"message": {"content": '{"columns":[{"type":"id","name":"id"}]}'}}
                ]
            }
        ]
        self.assertEqual(assistant("test").columns[0].name, "id")
        call.assert_called_once()
        self.assertEqual(
            call.call_args.args[0],
            "https://foundation-models.api.cloud.ru/v1/chat/completions",
        )
        self.assertEqual(
            call.call_args.kwargs["headers"]["Authorization"], "Bearer test"
        )
        self.assertEqual(
            call.call_args.kwargs["json"]["model"], "GigaChat/GigaChat-4-708B-A41"
        )

    def test_quality(self):
        plan = Plan(columns=[{"name": "city", "type": "city", "action": "mask"}])
        r = self.client.post(
            "/api/run",
            data={"plan": plan.model_dump_json(), "with_report": "true"},
            files={"file": ("a.csv", b'city\nA\nA\nB\n""\n')},
        )
        metrics = r.json()["report"][0]
        self.assertEqual(
            metrics["before"], {"missing": 1, "distinct": 2, "top_percent": 66.67}
        )
        self.assertEqual(
            metrics["after"], {"missing": 1, "distinct": 1, "top_percent": 100}
        )

    def test_assets(self):
        if (WEB / "index.html").exists():
            self.assertEqual(self.client.get("/").status_code, 200)
            for path in (WEB / "assets").iterdir():
                self.assertEqual(
                    self.client.get("/assets/" + path.name).status_code, 200
                )
        else:
            self.assertEqual(self.client.get("/").status_code, 503)
        self.assertEqual(
            self.client.get("/static/../llm/prompts/plan.md").status_code, 404
        )

    @patch("src.llm.planner.complete")
    def test_dota(self, complete):
        complete.return_value = {
            "rows": 6,
            "columns": [
                {"name": "id", "type": "id"},
                {"name": "hero", "type": "text", "examples": ["Axe", "Lina", "Pudge"]},
                {
                    "name": "attribute",
                    "type": "catalog",
                    "examples": ["Strength", "Intelligence", "Strength"],
                },
            ],
        }
        p = self.client.post("/api/ai", data={"prompt": "Герои Доты 2"}).json()
        plan = Plan.model_validate(p)
        rows = self.client.post(
            "/api/run", data={"plan": plan.model_dump_json()}
        ).json()
        self.assertEqual(rows, generate_rows(plan))
        self.assertEqual([r[0] for r in rows], list(range(1, 7)))
        for start in [0, 3]:
            self.assertCountEqual(
                [row[1:] for row in rows[start : start + 3]],
                [["Axe", "Strength"], ["Lina", "Intelligence"], ["Pudge", "Strength"]],
            )
        complete.assert_called_once()

    @patch("src.llm.planner.complete")
    def test_bad_examples(self, complete):
        for fields in [
            [{"name": "hero", "type": "text"}],
            [{"name": "hero", "type": "category"}],
            [{"name": "hero", "type": "catalog", "examples": ["Значение19383781"]}],
            [
                {"name": "hero", "type": "catalog", "examples": ["Axe", "Lina"]},
                {"name": "attribute", "type": "catalog", "examples": ["Strength"]},
            ],
        ]:
            complete.return_value = {"columns": fields}
            self.assertEqual(
                self.client.post(
                    "/api/ai", data={"prompt": "Герои Доты 2"}
                ).status_code,
                502,
            )

    @patch("src.llm.batches.complete")
    def test_extend(self, complete):
        request = {"prompt": "Герои Доты 2", "fields": ["hero"], "records": [["Axe"]]}
        complete.return_value = {"records": [["Axe"], ["Lina"], ["Lina"]]}
        self.assertEqual(
            self.client.post("/api/ai/extend", json=request).json(), [["Lina"]]
        )
        complete.return_value = {"records": [["Axe"]]}
        self.assertEqual(
            self.client.post("/api/ai/extend", json=request).status_code, 422
        )
        complete.return_value = {"records": [["Lina", "extra"]]}
        self.assertEqual(
            self.client.post("/api/ai/extend", json=request).status_code, 502
        )

    def test_dependency_order(self):
        plan = Plan(
            rows=200,
            columns=[
                {
                    "type": "lookup",
                    "name": "street",
                    "depends_on": "city",
                    "mapping": {"M": ["Arbat", "Tverskaya"], "B": ["Main"]},
                },
                {
                    "type": "lookup",
                    "name": "city",
                    "depends_on": "country",
                    "mapping": {"RU": ["M"], "UK": ["B"]},
                },
                {"type": "category", "name": "country", "choices": "RU, UK"},
            ],
        )
        rows = generate_rows(plan)
        self.assertEqual(rows, generate_rows(plan))
        self.assertEqual(
            set(map(tuple, rows)),
            {("Arbat", "M", "RU"), ("Tverskaya", "M", "RU"), ("Main", "B", "UK")},
        )
        self.assertEqual(
            self.client.post("/api/generate", json=plan.model_dump()).json()["rows"],
            rows,
        )

    def test_unresolved_rules(self):
        child = {
            "type": "lookup",
            "name": "city",
            "depends_on": "country",
            "mapping": {"RU": ["M"]},
        }
        for parents in [
            [],
            [
                {
                    "type": "lookup",
                    "name": "country",
                    "depends_on": "city",
                    "mapping": {"M": ["RU"]},
                }
            ],
            [{"type": "catalog", "name": "country", "examples": ["RU", "UK"]}],
        ]:
            response = self.client.post(
                "/api/generate", json={"columns": [child, *parents]}
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("city", response.json()["detail"])

    @patch("src.llm.batches.complete")
    def test_batch_unique(self, complete):
        import json

        request = {
            "prompt": "Dota 2",
            "fields": ["hero", "attribute"],
            "records": [["Axe", "S"]] + [[str(i), "X"] for i in range(500)],
            "limit": 2,
            "unique_by": 0,
        }
        complete.return_value = {
            "records": [
                ["AXE", "Y"],
                ["Lina", "I"],
                ["lina", "Z"],
                ["Pudge", "S"],
                ["Sniper", "A"],
            ]
        }
        self.assertEqual(
            self.client.post("/api/ai/extend", json=request).json(),
            [["Lina", "I"], ["Pudge", "S"]],
        )
        sent = json.loads(complete.call_args.args[1])
        self.assertEqual(len(sent["records"]), 100)
        self.assertEqual(sent["offset"], 501)
        request["records"].append(["axe", "I"])
        self.assertEqual(
            self.client.post("/api/ai/extend", json=request).status_code, 400
        )
        complete.assert_called_once()

    @patch.object(config, "PASSWORD", "test")
    def test_admin(self):
        self.client.post("/login", data={"password": "test"})
        data = {"login": "demo", "password": "example-pass", "role": "analyst"}
        self.assertEqual(
            self.client.post("/api/admin/users", json=data).status_code, 200
        )
        other = TestClient(app, headers={"X-App": "synth"})
        self.assertEqual(other.post("/login", data=data).status_code, 200)
        self.assertEqual(other.get("/api/admin/users").status_code, 403)
        self.assertEqual(other.get("/api/admin/audit").status_code, 403)
        self.assertEqual(other.get("/api/config").status_code, 200)
        self.client.post("/api/admin/block", json={"login": "demo", "blocked": True})
        self.assertEqual(other.get("/api/config").status_code, 401)
        self.assertEqual(other.post("/login", data=data).status_code, 401)
        events = self.client.get("/api/admin/audit", params={"login": "demo"}).json()
        self.assertTrue(events)
        self.assertTrue(
            all(x["login"] == "demo" and "example-pass" not in str(x) for x in events)
        )

    @patch.object(config, "PASSWORD", "test")
    def test_dictionaries(self):
        self.client.post("/login", data={"password": "test"})
        data = {
            "kind": "city",
            "locale": "EN",
            "values": ["London", "London", "Oxford"],
        }
        self.assertEqual(
            self.client.post("/api/admin/dictionaries", json=data).status_code, 200
        )
        self.assertEqual(
            self.client.get("/api/dictionaries").json()[0]["values"],
            ["London", "Oxford"],
        )
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/dictionaries").status_code, 401)

    def test_history(self):
        plan = {"rows": 4, "columns": [{"type": "id", "name": "id"}]}
        self.client.post("/api/generate?with_report=false", json=plan)
        self.client.post("/api/generate", json=plan)
        history = self.client.get("/api/history").json()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["row_count"], 4)
        self.assertEqual(history[0]["action"], "Генерация")
