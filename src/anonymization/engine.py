import hmac
import random
import secrets
from datetime import datetime

from fastapi import HTTPException

from src.core.schema import Plan
from src.generation.engine import generate


def year(value):
    day = value.strip().split("T")[0].split(" ")[0].replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return str(datetime.strptime(day, fmt).year)
        except ValueError:
            continue
    raise ValueError()


def anonymize(plan: Plan, source, progress=None):
    rng = random.Random(secrets.randbits(128))

    def transform(c, index):
        make = generate(c, rng) if c.action == "replace" else None
        key = secrets.token_bytes(32)
        mapping = {}
        if c.action == "shuffle":
            values = [row[index] for row in source if row[index]]
            rng.shuffle(values)

        def apply(value):
            if not value or c.action == "keep":
                return value
            if c.action == "mask":
                return "***"
            if c.action == "suppress":
                return ""
            if c.action == "partial":
                return "***" + value[-2:] if len(value) > 4 else "***"
            if c.action == "hash":
                return hmac.digest(key, value.encode(), "sha256").hex()
            if c.action == "shuffle":
                return values.pop()
            if c.action == "year":
                return year(value)
            if c.action == "bucket":
                start = int(value) // c.width * c.width
                return f"{start}…{start + c.width - 1}"
            if value not in mapping:
                if c.action == "token":
                    mapping[value] = f"T-{secrets.token_hex(8)}"
                else:
                    mapping[value] = (
                        secrets.token_hex(10)
                        if c.type == "id"
                        else make(len(mapping) + 1)
                    )
            return mapping[value]

        return apply

    functions = [transform(c, i) for i, c in enumerate(plan.columns)]
    result = []
    for i, row in enumerate(source):
        if progress and i % 512 == 0:
            progress(i / len(source))
        out = []
        for j, (fn, value) in enumerate(zip(functions, row)):
            try:
                out.append(fn(value))
            except ValueError:
                c = plan.columns[j]
                expected = (
                    "дата ДД.ММ.ГГГГ или ГГГГ-ММ-ДД"
                    if c.action == "year"
                    else "целое число"
                )
                raise HTTPException(
                    400,
                    f"Столбец «{c.name}», строка данных {i + 1}. Ожидается {expected}.",
                ) from None
        result.append(out)
    return result
