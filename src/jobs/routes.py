import secrets

from fastapi import APIRouter, HTTPException, Request, Response

from src.admin.store import digest
from src.jobs import queue

router = APIRouter(prefix="/api/jobs")


def owner(request):
    return digest(request.cookies.get("sid") or request.cookies.get("job_session", ""))


def local_cookie(request, response):
    if "job_session" not in request.cookies:
        token = secrets.token_hex(32)
        response.set_cookie("job_session", token, httponly=True, samesite="strict")
        if not request.cookies.get("sid"):
            return digest(token)
    return owner(request)


@router.get("")
def recent(request: Request):
    with queue.lock:
        return [
            j.snapshot()
            for j in reversed(queue.jobs.values())
            if j.owner == owner(request)
        ]


@router.get("/{job_id}")
def status(request: Request, job_id: str):
    with queue.lock:
        return queue.get(owner(request), job_id).snapshot()


@router.post("/{job_id}/cancel")
def cancel(request: Request, job_id: str):
    with queue.lock:
        job = queue.get(owner(request), job_id)
        if not job.expires:
            job.cancelled = True
            job.status = "cancelling"
        return job.snapshot()


@router.get("/{job_id}/result")
def result(request: Request, job_id: str):
    with queue.lock:
        job = queue.get(owner(request), job_id)
        if job.status != "done":
            raise HTTPException(409, "Результат пока недоступен.")
        return Response(job.payload, media_type="application/json")
