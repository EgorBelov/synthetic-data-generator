import io
import unittest
from unittest.mock import patch

import openpyxl
from fastapi.testclient import TestClient
import app


class Tests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app, headers={"X-App":"synth"})
        self.client.post("/login", data={"password":app.PASSWORD})

    def test_seed(self):
        plan = app.Plan(rows=100, columns=[dict(name="age",type="integer",low=18,high=40)])
        rows = app.process(plan)
        self.assertEqual(rows, app.process(plan))
        self.assertTrue(all(18 <= row[0] <= 40 for row in rows))

    def test_rules(self):
        columns = [dict(name=a,type="email",action=a) for a in ["mask","hash","replace","keep"]]
        plan = app.Plan(columns=columns)
        rows = app.process(plan, [["abc"]*4]*2 + [[""]*4])
        self.assertEqual(rows[0],rows[1])
        self.assertEqual(rows[2],[""]*4)
        self.assertEqual(rows[0][0],"***")
        self.assertEqual(len(rows[0][1]),64)
        self.assertNotEqual(rows[0][2],"abc")
        self.assertEqual(rows[0][3],"abc")

    def test_file(self):
        files = {"file":("a.csv","почта;возраст\na@example.org;25\n".encode("cp1251"))}
        result = self.client.post("/api/analyze",files=files).json()
        self.assertEqual([x["type"] for x in result["columns"]],["email","integer"])
        plan = app.Plan(columns=result["columns"])
        response = self.client.post("/api/run",data={"plan":plan.model_dump_json()},files=files)
        self.assertEqual(response.status_code,200)
        self.assertNotIn("a@example.org",response.text)

    def test_excel(self):
        binary = self.client.post("/api/xlsx",json=[["name"],["=1+1"]]).content
        book = openpyxl.load_workbook(io.BytesIO(binary))
        self.assertEqual(book.active["A2"].data_type,"s")
        data = self.client.post("/api/analyze",files={"file":("a.xlsx",binary)}).json()
        self.assertEqual(data["sample"],[["=1+1"]])

    def test_bad_plan(self):
        with self.assertRaises(ValueError):
            app.Plan(columns=[dict(name="x",type="id")]*2)

    @patch.object(app,"PASSWORD","test")
    def test_auth(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/config").status_code,401)
        self.assertEqual(self.client.post("/login",data={"password":"bad"}).status_code,401)
        self.client.post("/login",data={"password":"test"})
        self.assertEqual(self.client.get("/api/config").status_code,200)

    @patch.object(app,"KEY","test")
    @patch("app.httpx.Client")
    def test_ai(self, client):
        call = client.return_value.__enter__.return_value.post
        call.return_value.raise_for_status.return_value.json.side_effect = [
            {"choices":[{"message":{"content":'{"columns":[{"type":"id","name":"id"}]}'}}]}
        ]
        self.assertEqual(app.assistant("test").columns[0].name,"id")
        call.assert_called_once()
        self.assertEqual(call.call_args.args[0], "https://foundation-models.api.cloud.ru/v1/chat/completions")
        self.assertEqual(call.call_args.kwargs["headers"]["Authorization"], "Bearer test")
        self.assertEqual(call.call_args.kwargs["json"]["model"], "GigaChat/GigaChat-4-708B-A41")
