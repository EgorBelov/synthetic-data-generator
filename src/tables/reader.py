import csv
import io
import re
import zipfile

import openpyxl
from fastapi import HTTPException

from src.core.schema import Column


def detect(name, values):
    sample = [x for x in values if x]
    for pattern, kind in [
        ("почт|email|e-mail", "email"),
        ("тел|phone|mobile", "phone"),
        ("город|city", "city"),
        ("фио|имя|фамил|name", "name"),
        ("дата|date|birth", "date"),
        (r"(^|_)id$|идентификатор", "id"),
    ]:
        if re.search(pattern, name.lower()):
            return kind
    for pattern, kind in [
        (r"\S+@\S+\.\S+", "email"),
        (r"[+78][\d ()-]{10,18}", "phone"),
        (r"\d{1,4}[./-]\d{1,2}[./-]\d{2,4}.*", "date"),
        (r"-?\d{1,12}", "integer"),
    ]:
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
            book = openpyxl.load_workbook(
                io.BytesIO(raw), read_only=True, data_only=True
            )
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
            iterator = csv.reader(
                io.StringIO(content), delimiter=max(",;\t", key=header.count)
            )
        names = [str(x or "").strip() for x in next(iterator)]
        if (
            not 1 <= len(names) <= 50
            or not all(names)
            or len(set(names)) != len(names)
            or max(map(len, names)) > 100
        ):
            raise ValueError()
        rows = []
        for row in iterator:
            if not row:
                continue
            if len(row) != len(names) or len(rows) >= min(
                100000, 1500000 // len(names)
            ):
                raise ValueError()
            rows.append(["" if x is None else str(x) for x in row])
        if not rows:
            raise ValueError()
        return names, rows
    except Exception:  # noqa: BLE001 - malformed workbooks raise parser-specific exceptions
        raise HTTPException(
            400,
            "Проверьте файл, уникальность заголовков и лимиты (10 МБ, 50 столбцов, 100 000 строк, 1,5 млн ячеек).",
        )


def analyze(file):
    names, rows = read_table(file)
    columns = []
    for i, name in enumerate(names):
        values = [r[i] for r in rows[:200]]
        kind = detect(name, values)
        c = Column(
            name=name,
            type=kind,
            action="replace" if kind in ("name", "city", "email", "phone") else "hash",
        )
        if kind == "integer":
            nums = [int(x) for x in values if x]
            c.low, c.high = min(nums), max(nums)
        columns.append(c)
    return {"columns": columns, "count": len(rows), "sample": rows[:20]}
