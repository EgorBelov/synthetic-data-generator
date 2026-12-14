import re

from fastapi import HTTPException

from src.core.schema import Plan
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
