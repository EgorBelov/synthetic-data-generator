from fastapi import HTTPException

from src.anonymization.engine import anonymize
from src.generation.distributions import synthesize
from src.generation.engine import generate_rows
from src.privacy.risk import assess
from src.quality.report import report


def process(spec, source=None, with_report=True, progress=None):
    def phase(ratio):
        if progress:
            progress(0.7 * ratio)

    if (
        spec.privacy
        and spec.privacy.enforce
        and (source is None or spec.distribution_fields)
    ):
        raise HTTPException(
            400, "Исключение малых групп доступно только при обезличивании."
        )
    if spec.distribution_fields:
        if source is None:
            raise HTTPException(
                400, "Для генерации по распределениям нужен исходный файл."
            )
        rows = synthesize(spec, source, phase)
    elif source is None:
        rows = generate_rows(spec, phase)
    else:
        rows = anonymize(spec, source, phase)
    phase(1)
    rows, risk = assess(spec, source, rows)
    if not with_report:
        return rows, {}
    columns = spec.columns
    if spec.distribution_fields:
        # The masking actions of the imported schema do not apply to sampling.
        columns = [c.model_copy(update={"action": "replace"}) for c in columns]
    metrics = report(
        columns, rows, source, lambda x: progress(0.75 + 0.25 * x) if progress else None
    )
    extra = {"report": metrics}
    if risk:
        extra["privacy"] = risk
    if spec.distribution_fields:
        extra["distribution_fields"] = spec.distribution_fields
    return rows, extra
