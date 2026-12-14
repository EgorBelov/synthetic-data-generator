import hmac
import csv, io, json, os, random, re, secrets, zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import dotenv

import httpx
import openpyxl
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError, model_validator

app = FastAPI(docs_url=None, redoc_url=None)
KEY = os.getenv("GIGACHAT_API_KEY", "").strip()
PASSWORD = os.getenv("APP_PASSWORD", "")
SESSION = secrets.token_hex(32)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and request.headers.get("x-app") != "synth":
        return Response(status_code=403)
    if PASSWORD and request.url.path.startswith("/api/") and request.cookies.get("sid") != SESSION:
        return Response(status_code=401)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/login")
def login(password: str = Form("")):
    if not secrets.compare_digest(password.encode(), PASSWORD.encode()):
        raise HTTPException(401, "Неверный пароль")
    res = Response("true")
    res.set_cookie("sid", SESSION, httponly=True, samesite="strict")
    return res


@app.get("/api/config")
def config():
    return {"ai": bool(KEY), "locked": bool(PASSWORD)}


class Column(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: Literal["id","name","email","phone","city","integer","date","category","text"]
    action: Literal["replace","mask","hash","keep"] = "replace"
    low: int = Field(0, ge=-10**12, le=10**12)
    high: int = Field(100, ge=-10**12, le=10**12)
    choices: str = Field("A, B, C", max_length=500)


class Plan(BaseModel):
    rows: int = Field(100, ge=1, le=100000)
    seed: int = 42
    columns: list[Column] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check(self):
        names = [c.name.strip() for c in self.columns]
        if len(set(names)) != len(names) or not all(names):
            raise ValueError()
        if self.rows * len(names) > 1500000:
            raise ValueError()
        for c in self.columns:
            if c.low > c.high or not any(x.strip() for x in c.choices.split(",")):
                raise ValueError()
        return self


def detect(name, values):
    sample = [x for x in values if x]
    for pattern, kind in [
        ("почт|email|e-mail", "email"), ("тел|phone|mobile", "phone"),
        ("город|city", "city"), ("фио|имя|фамил|name", "name"),
        ("дата|date|birth", "date"), (r"(^|_)id$|идентификатор", "id")
    ]:
        if re.search(pattern, name.lower()):
            return kind
    for pattern, kind in [(r"\S+@\S+\.\S+", "email"), (r"[+78][\d ()-]{10,18}", "phone"),
                          (r"\d{1,4}[./-]\d{1,2}[./-]\d{2,4}.*", "date"), (r"-?\d{1,12}", "integer")]:
        if sample and all(re.fullmatch(pattern, x) for x in sample):
            return kind
    return "text"


def read_table(file):
    try:
        raw = file.file.read(10_000_001)
        if len(raw) > 10_000_000:
            raise ValueError()
        if file.filename.lower().endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if sum(z.file_size for z in archive.infolist()) > 60_000_000:
                    raise ValueError()
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = book.worksheets[0]
            if (sheet.max_column or 0) > 50:
                raise ValueError()
            iterator = sheet.values
        else:
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("cp1251")
            header = content.splitlines()[0]
            iterator = csv.reader(io.StringIO(content), delimiter=max(",;\t", key=header.count))
        names = [str(x or "").strip() for x in next(iterator)]
        if not 1 <= len(names) <= 50 or not all(names) or len(set(names)) != len(names) or max(map(len,names)) > 100:
            raise ValueError()
        rows = []
        for row in iterator:
            if not row:
                continue
            if len(row) != len(names) or len(rows) >= min(100000,1500000//len(names)):
                raise ValueError()
            rows.append(["" if x is None else str(x) for x in row])
        if not rows:
            raise ValueError()
        return names, rows
    except Exception:
        raise HTTPException(400, "Проверьте файл, уникальность заголовков и лимиты (10 МБ, 50 столбцов, 100 000 строк, 1,5 млн ячеек).")


@app.post("/api/analyze")
def analyze(file: UploadFile):
    names, rows = read_table(file)
    columns = []
    for i, name in enumerate(names):
        values = [r[i] for r in rows[:200]]
        kind = detect(name, values)
        c = Column(name=name, type=kind, action="replace" if kind in ("name","city","email","phone") else "hash")
        if kind == "integer":
            nums = [int(x) for x in values if x]
            c.low, c.high = min(nums), max(nums)
        columns.append(c)
    return {"columns": columns, "count": len(rows), "sample": rows[:20]}


def generate(c, rng):
    options = [s.strip() for s in c.choices.split(",") if s.strip()]
    pick = rng.choice
    if c.type == "name":
        def person(i):
            female = rng.randrange(2)
            surname = pick("Иванов Смирнов Петров Кузнецов Попов Орлов Волков Белов Соколов Морозов Зайцев".split())
            first = pick(("Алексей Иван Олег Антон Пётр Михаил Егор Илья","Анна Мария Вера Ирина Ольга Елена Дарья Юлия")[female].split())
            middle = pick("Иван Петр Олег Роман Семён Антон".split()) + ("ович","овна")[female]
            return surname + ("а" if female else "") + " " + first + " " + middle
        return person
    return {
        "id": lambda i: i,
        "phone": lambda i: f"+7 000 {rng.randrange(1000):03} {rng.randrange(100):02} {rng.randrange(100):02}",
        "email": lambda i: f"user{i}.{rng.randrange(10000)}@example.org",
        "city": lambda i: pick(("Москва","Казань","Тула","Омск","Самара","Уфа","Санкт-Петербург","Пермь","Воронеж")),
        "integer": lambda i: rng.randint(c.low,c.high),
        "category": lambda i: pick(options),
        "date": lambda i: str(date(1970,1,1)+timedelta(days=rng.randrange(20089))),
        "text": lambda i: f"Значение {rng.randrange(10**8):08}"
    }[c.type]


def process(plan, source=None):
    rng = random.Random(plan.seed if source is None else secrets.randbits(128))
    def transform(c):
        make = generate(c, rng)
        key = secrets.token_bytes(32)
        mapping = {}
        def apply(value):
            if not value or c.action == "keep":
                return value
            if c.action == "mask":
                return "***"
            if c.action == "hash":
                return hmac.digest(key,value.encode(),"sha256").hex()
            if value not in mapping:
                mapping[value] = secrets.token_hex(10) if c.type == "id" else make(len(mapping)+1)
            return mapping[value]
        return make if source is None else apply
    functions = [transform(c) for c in plan.columns]
    if source is None:
        return [[f(i) for f in functions] for i in range(1,plan.rows+1)]
    return [[f(x) for f,x in zip(functions,row)] for row in source]


@app.post("/api/run")
def run(plan: str = Form(), file: UploadFile | None = File(None)):
    try:
        spec = Plan.model_validate_json(plan)
    except ValidationError:
        raise HTTPException(400,"Проверьте названия, диапазоны, категории и объём (до 1,5 млн ячеек).")
    source = None
    if file:
        names, source = read_table(file)
        if names != [c.name for c in spec.columns]:
            raise HTTPException(400,"Загрузите файл заново")
    rows = process(spec, source)
    return Response(json.dumps(rows,ensure_ascii=False),media_type="application/json")


@app.post("/api/xlsx")
def excel(rows: list[list[str|int]]):
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet()
    for row in rows:
        cells = []
        for x in row:
            cell = openpyxl.cell.WriteOnlyCell(sheet,value=x)
            if isinstance(x,str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    data = io.BytesIO()
    book.save(data)
    return Response(data.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/ai")
def assistant(prompt: str = Form(min_length=3,max_length=1500)):
    if not KEY:
        raise HTTPException(503,"Задайте GIGACHAT_API_KEY и перезапустите сервер")
    instructions = ('Верни только JSON вида {"rows":100,"columns":[{"name":"age","type":"integer","low":18,"high":70}]}. '
                    'Для идентификатора id используй тип id, не integer. Типы id,name (ФИО),email,phone,city,integer,date,category (choices строкой через запятую),text. До 100000 строк.')
    try:
        with httpx.Client(timeout=40, verify=os.getenv("SSL_CERT_FILE") or True) as client:
            reply = client.post(
                "https://foundation-models.api.cloud.ru/v1/chat/completions",
                headers={"Authorization": "Bearer " + KEY.removeprefix("Bearer ").strip()},
                json={
                    "model": "GigaChat/GigaChat-4-708B-A41",
                    "messages": [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            answer = reply.raise_for_status().json()["choices"][0]["message"]["content"]
            return Plan.model_validate_json(answer[answer.index("{"):answer.rindex("}")+1])
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise HTTPException(429, "Cloud.ru ограничил запросы. Повторите позже или проверьте квоту.") from None
        raise HTTPException(502, f"Cloud.ru вернул HTTP {status}. Проверьте доступ к модели и ключ API.") from None
    except httpx.RequestError:
        raise HTTPException(502, "Не удалось подключиться к Cloud.ru. Проверьте сеть и сертификаты.") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(502, "GigaChat не вернул допустимую схему. Уточните описание.") from None
