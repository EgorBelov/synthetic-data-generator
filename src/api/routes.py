import json
import secrets
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from src.anonymization.engine import anonymize
from src.core import config
from src.core.schema import Plan
from src.generation.engine import generate_rows
from src.llm.planner import Extension, assistant, extend
from src.quality.report import report
from src.tables.excel import excel
from src.tables.reader import analyze, read_table

WEB = config.ROOT / "src" / "web"
app = FastAPI(docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
SESSION = secrets.token_hex(32)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and request.headers.get("x-app") != "synth":
        return Response(status_code=403)
    if (
        config.PASSWORD
        and request.url.path.startswith("/api/")
        and request.cookies.get("sid") != SESSION
    ):
        return Response(status_code=401)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.post("/login")
def login(password: str = Form("")):
    if not secrets.compare_digest(password.encode(), config.PASSWORD.encode()):
        raise HTTPException(401, "Неверный пароль")
    res = Response("true")
    res.set_cookie("sid", SESSION, httponly=True, samesite="strict")
    return res


@app.get("/api/config")
def settings():
    return {"ai": bool(config.KEY), "locked": bool(config.PASSWORD)}


@app.post("/api/analyze")
def inspect_table(file: UploadFile):
    return analyze(file)


@app.post("/api/ai")
def create_plan(prompt: str = Form(min_length=3, max_length=1500)):
    return assistant(prompt)


@app.post("/api/run")
def run(
    with_report: bool = Form(False),
    plan: str = Form(),
    file: Annotated[UploadFile | None, File()] = None,
):
    try:
        spec = Plan.model_validate_json(plan)
    except ValidationError:
        raise HTTPException(
            400,
            "Проверьте названия, диапазоны, категории, длину справочников и объём (до 1,5 млн ячеек).",
        )
    source = None
    if file:
        names, source = read_table(file)
        if names != [c.name for c in spec.columns]:
            raise HTTPException(400, "Загрузите файл заново")
    rows = generate_rows(spec) if source is None else anonymize(spec, source)
    if with_report:
        rows = {"rows": rows, "report": report(spec.columns, rows, source)}
    return Response(json.dumps(rows, ensure_ascii=False), media_type="application/json")


@app.post("/api/xlsx")
def download_excel(rows: list[list[str | int]]):
    return Response(
        excel(rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/api/ai/extend")
def add_examples(request: Extension):
    return extend(request)
