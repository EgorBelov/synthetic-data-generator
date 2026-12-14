from collections import Counter


def profile(rows, index):
    counts = Counter(row[index] for row in rows)
    missing = counts.pop("", 0)
    total = len(rows) - missing
    return {
        "missing": missing,
        "distinct": len(counts),
        "top_percent": round(100 * max(counts.values(), default=0) / total, 2)
        if total
        else None,
    }


def report(columns, rows, source=None):
    return [
        {
            "name": c.name,
            "before": profile(source, i) if source is not None else None,
            "after": profile(rows, i),
        }
        for i, c in enumerate(columns)
    ]
