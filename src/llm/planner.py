import re

from fastapi import HTTPException
from pydantic import BaseModel, Field

from src.core.schema import Entry, Plan
from src.llm.client import complete

PLACEHOLDER = re.compile(
    r"(?:значение|пример|value|example)[\s_#-]*\d+|\.{3}|…", re.IGNORECASE
)


def check_values(values):
    if (
        not isinstance(values, list)
        or not values
        or any(PLACEHOLDER.fullmatch(v.strip()) for v in values)
    ):
        raise ValueError("Нет содержательных примеров")


def assistant(prompt: str) -> Plan:
    data = complete("plan", prompt)
    try:
        for column in data["columns"]:
            kind = column["type"]
            if column.get("examples"):
                column["type"] = "catalog"
            elif kind in ("category", "text", "catalog"):
                options = column.get("choices", [])
                if isinstance(options, str):
                    options = [x.strip() for x in options.split(",") if x.strip()]
                check_values(options)
                if kind == "category":
                    column["choices"] = ", ".join(options)
                else:
                    column.update(type="catalog", examples=options)
            if column["type"] == "catalog":
                column.pop("choices", None)
                check_values(column["examples"])
        return Plan.model_validate(data)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(
            502,
            "GigaChat не заполнил схему корректными примерами. Уточните поля и запросите конкретные значения.",
        ) from None


class Extension(BaseModel):
    prompt: str = Field(min_length=3, max_length=1500)
    fields: list[Entry] = Field(min_length=1, max_length=50)
    records: list[list[Entry]] = Field(min_length=1, max_length=255)


def extend(request: Extension):
    if any(len(row) != len(request.fields) for row in request.records):
        raise HTTPException(400, "Проверьте длину справочников")
    content = request.model_dump_json()
    if len(content) > 50000:
        raise HTTPException(400, "Справочник слишком большой для дополнения")
    data = complete("extend", content)
    try:
        new = data["records"]
        if not isinstance(new, list):
            raise TypeError()
        if new:
            validated = Extension(
                prompt=request.prompt, fields=request.fields, records=new
            )
            seen = set(map(tuple, request.records))
            added = []
            for row in validated.records:
                if len(row) != len(request.fields):
                    raise ValueError()
                check_values(row)
                if tuple(row) not in seen:
                    seen.add(tuple(row))
                    added.append(row)
            if added:
                return added[: min(20, 256 - len(request.records))]
    except (TypeError, KeyError, ValueError):
        raise HTTPException(502, "GigaChat вернул некорректные записи") from None
    raise HTTPException(422, "Модель не предложила новых записей")
