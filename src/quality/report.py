from collections import Counter


def percent(value):
    return round(value, 3 if value < 0.01 or value > 99.99 else 2)


def profile(counts):
    total = sum(counts.values()) - counts.get("", 0)
    return {
        "missing": counts.get("", 0),
        "distinct": len(counts) - int("" in counts),
        "top_percent": percent(
            100 * max(n for x, n in counts.items() if x != "") / total
        )
        if total
        else None,
    }


def histogram(series, step=1):
    numeric = []
    for counts in series:
        values = Counter()
        for value, n in counts.items():
            if value != "":
                values[
                    int(str(value).split("…")[0] if step > 1 else value) // step
                ] += n
        numeric.append(values)
    low = min(min(v) for v in numeric if v)
    high = max(max(v) for v in numeric if v)
    width = (high - low) // 8 + 1
    labels = [
        str(a)
        if width == step == 1
        else f"{a * step}…{min(high + 1, a + width) * step - 1}"
        for a in range(low, high + 1, width)
    ]
    bars = []
    for values in numeric:
        bins = [0] * len(labels)
        for value, n in values.items():
            bins[(value - low) // width] += n
        bars.append(bins)
    return labels, bars


def distribution(c, series):
    # Compare frequencies without returning raw category values from source files.
    kind = "rank"
    if c.type == "integer" and (
        len(series) == 1 or c.action in ("keep", "replace", "shuffle", "bucket")
    ):
        try:
            labels, bars = histogram(
                series, c.width if len(series) > 1 and c.action == "bucket" else 1
            )
            kind = "integer"
        except ValueError:
            pass
    if kind == "rank":
        size = min(8, max(len(s) - int("" in s) for s in series))
        labels = [f"№ {i + 1}" for i in range(size)]
        tail = any(len(s) - int("" in s) > 8 for s in series)
        if tail:
            labels.append("Другие")
        bars = []
        for s in series:
            freqs = sorted((n for x, n in s.items() if x != ""), reverse=True)
            bars.append(
                (freqs + [0] * size)[:size] + ([sum(freqs[size:])] if tail else [])
            )
    distance = None
    if len(bars) == 2 and all(map(sum, bars)):
        a, b = bars
        na, nb = sum(a), sum(b)
        distance = percent(50 * sum(abs(x / na - y / nb) for x, y in zip(a, b)))
    return {
        "kind": kind,
        "labels": labels,
        "before": bars[0] if len(series) == 2 else None,
        "after": bars[-1],
        "distance": distance,
    }


def report(columns, rows, source=None, progress=None):
    output = []
    for i, c in enumerate(columns):
        if progress:
            progress(i / len(columns))
        series = [
            Counter(row[i] for row in dataset)
            for dataset in (source, rows)
            if dataset is not None
        ]
        output.append(
            {
                "name": c.name,
                "before": profile(series[0]) if source is not None else None,
                "after": profile(series[-1]),
                "distribution": distribution(c, series),
            }
        )
    return output
