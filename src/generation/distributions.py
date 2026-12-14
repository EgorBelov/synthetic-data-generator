"""Seeded, independent stratified sampling of allowed source columns."""

import random
from collections import Counter

from fastapi import HTTPException

from src.generation.engine import generate_rows
from src.privacy.detection import inspect_column


def sample(values, size, rng):
    # A random start and equal steps on the empirical CDF give each value
    # either floor or ceil of its expected count, including the missing bin.
    counts = Counter(values)
    offset = rng.randrange(len(values))
    out = []
    edge = 0
    for value, n in counts.items():
        edge += n * size
        while len(out) * len(values) + offset < edge:
            out.append(value)
    rng.shuffle(out)
    return out


def synthesize(plan, source, progress=None):
    rng = random.Random(plan.seed)
    rows = generate_rows(plan, lambda x: progress(x * 0.45) if progress else None)
    for i, c in enumerate(plan.columns):
        if progress:
            progress(0.45 + 0.55 * i / len(plan.columns))
        values = [row[i] for row in source]
        if c.name in plan.distribution_fields:
            inferred, finding = inspect_column(c.name, values)
            if not finding["eligible"] or c.type != inferred.type:
                raise HTTPException(
                    400,
                    f"Для «{c.name}» нельзя использовать исходные значения. Проверьте тип и признаки персональных данных.",
                )
            if c.type == "integer":
                values = [int(x) if x.strip() else "" for x in values]
            result = sample(values, plan.rows, rng)
            for row, value in zip(rows, result):
                row[i] = value
        elif "" in values:
            # For identifiers and other generators only reuse the missing rate.
            for row, missing in zip(
                rows, sample([v == "" for v in values], plan.rows, rng)
            ):
                if missing:
                    row[i] = ""
    return rows
