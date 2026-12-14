import json
from unicodedata import normalize

from fastapi import HTTPException
from pydantic import BaseModel, Field

from src.core.schema import MAX_RECORDS, Entry
from src.llm.client import complete
from src.llm.planner import check_values


class Extension(BaseModel):
    prompt: str = Field(min_length=3, max_length=1500)
    fields: list[Entry] = Field(min_length=1, max_length=50)
    records: list[list[Entry]] = Field(min_length=1, max_length=MAX_RECORDS - 1)
    limit: int = Field(default=20, ge=1, le=20)
    unique_by: int | None = Field(default=None, ge=0)


class Batch(BaseModel):
    records: list[list[Entry]] = Field(max_length=100)


def key(row, index):
    values = row if index is None else [row[index]]
    return tuple(" ".join(normalize("NFKC", x).casefold().split()) for x in values)


def context(request, limit):
    # Bound provider context independently of the size of the full local catalog.
    data = request.model_dump(exclude={"records", "unique_by"})
    data.update(limit=limit, offset=len(request.records), records=[])
    if request.unique_by is not None:
        data["unique_field"] = request.fields[request.unique_by]
    remaining = 16000
    for row in reversed(request.records[-100:]):
        remaining -= sum(map(len, row))
        if remaining < 0:
            break
        data["records"].append(row)
    data["records"].reverse()
    return json.dumps(data, ensure_ascii=False)


def extend(request: Extension):
    width = len(request.fields)
    index = request.unique_by
    if index is not None and index >= width:
        raise HTTPException(
            400, "Выберите существующее поле для проверки уникальности."
        )
    if any(len(row) != width for row in request.records):
        raise HTTPException(400, "Проверьте длину справочников.")
    seen = {key(row, index) for row in request.records}
    if len(seen) != len(request.records):
        raise HTTPException(
            400,
            "В справочнике уже есть повторы. Исправьте их или измените критерий уникальности.",
        )
    limit = min(request.limit, MAX_RECORDS - len(request.records))
    data = complete("extend", context(request, limit))
    try:
        added = []
        for row in Batch.model_validate(data).records:
            if len(row) != width:
                raise ValueError()
            check_values(row)
            fingerprint = key(row, index)
            if fingerprint not in seen:
                added.append(row)
                seen.add(fingerprint)
            if len(added) == limit:
                break
    except (TypeError, ValueError):
        raise HTTPException(502, "GigaChat вернул некорректные записи") from None
    if not added:
        raise HTTPException(422, "Модель не предложила новых записей")
    return added
