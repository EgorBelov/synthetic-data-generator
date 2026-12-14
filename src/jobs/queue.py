"""Small in-process queue. Only audit metadata goes to SQLite."""

import io
import json
import secrets
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import RLock, Timer
from time import time

from fastapi import HTTPException, UploadFile

from src.admin.store import audit
from src.anonymization.engine import anonymize
from src.generation.engine import generate_rows
from src.quality.report import report
from src.tables.reader import read_table

TTL = 600
MAX_BYTES = 128 * 1024 * 1024
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dataset")
lock = RLock()


@dataclass
class Job:
    owner: bytes
    login: str
    action: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(18))
    created: int = field(default_factory=lambda: int(time()))
    status: str = "queued"
    progress: int = 0
    count: int | None = None
    error: str | None = None
    payload: bytes | None = None
    cancelled: bool = False
    expires: int | None = None

    def snapshot(self):
        return {
            k: getattr(self, k)
            for k in (
                "id",
                "created",
                "action",
                "status",
                "progress",
                "count",
                "error",
                "expires",
            )
        }

    def update(self, value):
        with lock:
            if self.cancelled:
                raise CancelledError()
            self.status = "running"
            self.progress = int(value)


jobs: dict[str, Job] = {}
_cleanup: Timer | None = None


def get(owner, job_id):
    job = jobs.get(job_id)
    if not job or job.owner != owner:
        raise HTTPException(404, "Задание недоступно или срок хранения истёк.")
    return job


def expire(job_id):
    with lock:
        jobs.pop(job_id, None)


def sweep():
    global _cleanup
    with lock:
        if _cleanup:
            _cleanup.cancel()
            _cleanup = None
        now = time()
        for job in list(jobs.values()):
            if job.expires and job.expires <= now:
                expire(job.id)
        next_expiry = min(
            (job.expires for job in jobs.values() if job.expires), default=None
        )
        if next_expiry is not None:
            _cleanup = Timer(max(0, next_expiry - now), sweep)
            _cleanup.daemon = True
            _cleanup.start()


def purge(owner=None, login=None):
    with lock:
        for job in list(jobs.values()):
            if job.owner == owner or job.login == login:
                job.cancelled = True
                expire(job.id)
        sweep()


def submit(owner, login, spec, upload=None):
    job = Job(owner, login, "Обезличивание" if upload else "Генерация")
    with lock:
        if sum(j.expires is None for j in jobs.values()) >= 4:
            raise HTTPException(
                429, "Очередь заполнена. Повторите после завершения текущих заданий."
            )
        jobs[job.id] = job
        pool.submit(work, job, spec, upload)
        return job.snapshot()


def source_rows(spec, file):
    if any(c.type == "lookup" for c in spec.columns):
        raise HTTPException(400, "Зависимые поля доступны только при генерации.")
    names, source = read_table(file)
    if names != [c.name for c in spec.columns]:
        raise HTTPException(400, "Загрузите файл заново")
    return source


def compute(job, spec, upload):
    job.update(1)
    source = None
    if upload:
        filename, raw = upload
        source = source_rows(spec, UploadFile(filename=filename, file=io.BytesIO(raw)))

    def progress(ratio):
        job.update(10 + 60 * ratio)

    job.update(10)
    rows = (
        generate_rows(spec, progress)
        if source is None
        else anonymize(spec, source, progress)
    )
    metrics = report(
        spec.columns, rows, source, lambda ratio: job.update(70 + 25 * ratio)
    )
    # Serialize bounded batches so a large Unicode table does not require
    # another full-size string and byte buffer before the size check.
    output = io.BytesIO()
    output.write(b'{"rows":[')
    for start in range(0, len(rows), 512):
        job.update(95 + 4 * start / len(rows))
        if start:
            output.write(b",")
        block = json.dumps(
            rows[start : start + 512], ensure_ascii=False, separators=(",", ":")
        )
        output.write(block[1:-1].encode())
        if output.tell() > MAX_BYTES:
            raise HTTPException(413, "Результат больше 128 МБ. Уменьшите объём.")
    output.write(b'],"report":')
    output.write(json.dumps(metrics, ensure_ascii=False).encode())
    output.write(b"}")
    return len(rows), output.getvalue()


def work(job, spec, upload):
    code = 200
    error = None
    count = payload = None
    try:
        count, payload = compute(job, spec, upload)
    except CancelledError:
        code = 499
    except HTTPException as exc:
        code, error = exc.status_code, exc.detail
    except Exception:  # noqa: BLE001 - never expose inputs or internal errors in job status
        code, error = 500, "Не удалось обработать задание."
    with lock:
        if job.cancelled:
            code, error = 499, None
        if code == 200:
            # Discard oldest completed results first. Never evict running jobs.
            saved = [j for j in jobs.values() if j.payload]
            total = sum(len(j.payload) for j in saved)
            if len(payload) > MAX_BYTES:
                code, error = 413, "Результат больше 128 МБ. Уменьшите объём."
            else:
                while total + len(payload) > MAX_BYTES or len(saved) >= 20:
                    old = saved.pop(0)
                    total -= len(old.payload)
                    expire(old.id)
        completed = [j for j in jobs.values() if j.expires]
        if len(completed) >= 50:
            expire(completed[0].id)
        job.expires = int(time()) + TTL
        job.error = error
        if code == 200:
            job.count, job.payload = count, payload
            job.status = "done"
            job.progress = 100
        else:
            job.status = "cancelled" if code == 499 else "failed"
        if not completed and job.id in jobs:
            sweep()
    audit(job.login, job.action, code, job.count)
