import json
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from src.admin import store
from src.admin.routes import router
from src.anonymization.engine import anonymize
from src.core import config
from src.core.dependencies import DependencyError
from src.core.schema import MAX_RECORDS, Plan
from src.generation.engine import generate_rows
from src.jobs import queue
from src.jobs import routes as jobs
from src.llm.batches import Extension, extend
from src.llm.planner import assistant
from src.quality.report import report
from src.tables.excel import excel
from src.tables.reader import analyze

WEB = config.ROOT / "src" / "web" / "dist"
app = FastAPI(docs_url=None, redoc_url=None)
app.include_router(router)
app.include_router(jobs.router)
app.mount(
    "/assets", StaticFiles(directory=WEB / "assets", check_dir=False), name="assets"
)

ACTIONS = {
    "/api/analyze": "Анализ файла",
    "/api/generate": "Генерация",
    "/api/run": "Обезличивание",
    "/api/ai": "Создание схемы",
    "/api/ai/extend": "Дополнение справочника",
    "/api/admin/users": "Создание пользователя",
    "/api/admin/block": "Изменение доступа",
    "/api/admin/dictionaries": "Загрузка справочника",
    "/api/xlsx": "Экспорт XLSX",
    "/api/logout": "Выход",
}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if request.method == "POST" and request.headers.get("x-app") != "synth":
        return Response(status_code=403)
    if path.startswith("/api/"):
        user = await run_in_threadpool(store.current, request.cookies.get("sid"))
        if not user:
            return Response(status_code=401)
        request.state.user = user
        if path.startswith("/api/admin/") and user["role"] != "admin":
            return Response(status_code=403)
    response = await call_next(request)
    if request.method == "POST" and path in ACTIONS:
        await run_in_threadpool(
            store.audit,
            request.state.user["login"],
            getattr(request.state, "action", ACTIONS[path]),
            response.status_code,
            getattr(request.state, "row_count", None),
        )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def home():
    if not (WEB / "index.html").exists():
        return Response(
            "Соберите интерфейс в src/web командами npm ci и npm run build.",
            status_code=503,
            media_type="text/plain",
        )
    return FileResponse(WEB / "index.html")


@app.post("/login")
def login(password: str = Form(""), login: str = Form("admin")):
    if not config.PASSWORD:
        return Response("true")
    user = login.strip().casefold()
    token = store.authenticate(user, password)
    store.audit(user if token else "—", "Вход", 200 if token else 401)
    if not token:
        raise HTTPException(401, "Неверный логин или пароль, либо доступ заблокирован.")
    res = Response("true")
    res.set_cookie("sid", token, httponly=True, samesite="strict", max_age=28800)
    return res


@app.get("/api/config")
def settings(request: Request, response: Response):
    jobs.local_cookie(request, response)
    return {
        "user": request.state.user,
        "ai": bool(config.KEY),
        "locked": bool(config.PASSWORD),
        "max_records": MAX_RECORDS,
    }


@app.post("/api/analyze")
def inspect_table(file: UploadFile):
    return analyze(file)


@app.post("/api/ai")
def create_plan(prompt: str = Form(min_length=3, max_length=1500)):
    return assistant(prompt)


@app.post("/api/run")
def run(
    request: Request,
    with_report: bool = Form(False),
    plan: str = Form(),
    file: Annotated[UploadFile | None, File()] = None,
):
    request.state.action = "Обезличивание" if file else "Генерация"
    return execute(request, parse_plan(plan), with_report, file)


def parse_plan(plan):
    try:
        return (
            Plan.model_validate(plan)
            if isinstance(plan, dict)
            else Plan.model_validate_json(plan)
        )
    except ValidationError as exc:
        cause = exc.errors(include_input=False)[0].get("ctx", {}).get("error")
        if isinstance(cause, DependencyError):
            raise HTTPException(400, str(cause)) from None
        raise HTTPException(
            400,
            "Проверьте названия, диапазоны, категории, длину справочников и объём (до 1,5 млн ячеек).",
        )


@app.post("/api/generate")
def generate_dataset(request: Request, data: dict, with_report: bool = True):
    if not with_report:
        request.state.action = "Предпросмотр"
    return execute(request, parse_plan(data), with_report, None)


def execute(request, spec, with_report, file):
    source = queue.source_rows(spec, file) if file else None
    rows = generate_rows(spec) if source is None else anonymize(spec, source)
    request.state.row_count = len(rows)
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


@app.post("/api/jobs", status_code=202)
async def enqueue(request: Request, response: Response):
    upload = None
    if request.headers.get("content-type", "").split(";")[0] == "application/json":
        plan = await request.body()
    else:
        async with request.form() as data:
            plan = data.get("plan", "")
            if not isinstance(plan, str):
                plan = await plan.read()
            file = data.get("file")
            if file is not None:
                if isinstance(file, str):
                    raise HTTPException(400, "Выберите файл.")
                raw = await file.read(10_000_001)
                if len(raw) > 10_000_000:
                    raise HTTPException(400, "Файл больше 10 МБ.")
                upload = (file.filename or "", raw)
    spec = await run_in_threadpool(parse_plan, plan)
    return queue.submit(
        jobs.local_cookie(request, response), request.state.user["login"], spec, upload
    )
