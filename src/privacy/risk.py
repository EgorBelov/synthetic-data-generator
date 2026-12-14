"""Measure equivalence classes without exporting their keys."""

from collections import Counter
from operator import itemgetter

from fastapi import HTTPException


def summary(counts, k):
    total = sum(counts.values())
    below = sum(n for n in counts.values() if n < k)
    return {
        "rows": total,
        "groups": len(counts),
        "minimum": min(counts.values()),
        "singletons": sum(n == 1 for n in counts.values()),
        "below": below,
        "below_percent": round(100 * below / total, 3),
        "max_risk": round(100 / min(counts.values()), 3),
        "mean_risk": round(100 * len(counts) / total, 3),
        "satisfied": below == 0,
    }


def assess(spec, source, rows):
    rule = spec.privacy
    if rule is None:
        return rows, None
    names = [c.name for c in spec.columns]
    key = itemgetter(*(names.index(field) for field in rule.fields))

    def groups(data):
        return Counter(map(key, data))

    before = summary(groups(source), rule.k) if source is not None else None
    counts = groups(rows)
    initial = summary(counts, rule.k)
    dropped = 0
    if rule.enforce and not initial["satisfied"]:
        dropped = initial["below"]
        if dropped == len(rows):
            raise HTTPException(
                400,
                "Все группы меньше k. Укрупните интервалы, обобщите даты или пересмотрите набор полей.",
            )
        rows = [row for row in rows if counts[key(row)] >= rule.k]
        counts = groups(rows)
    return rows, {
        "fields": rule.fields,
        "k": rule.k,
        "before": before,
        "initial": initial,
        "after": summary(counts, rule.k),
        "dropped": dropped,
    }
