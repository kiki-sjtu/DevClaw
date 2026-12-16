"""Tenant-scoped async jobs. The caller receives an opaque handle."""
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from gateway.auth import require_api_key
from gateway.limiter import limiter
from tasks.queue import enqueue_issue, get_job_result

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    user_id: str = Field(default="anonymous", min_length=1, max_length=128)
    conversation_id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=128)


def internal_id(tenant, public_id):
    return sha256(f"{len(tenant)}:{tenant}:{public_id}".encode()).hexdigest()


@router.post("", status_code=202)
@limiter.limit("10/minute")
async def submit_async(body: JobRequest, request: Request, tenant: str = Depends(require_api_key)):
    public_id = uuid4().hex
    payload = {**body.model_dump(), "tenant_id": tenant, "channel": "web"}
    await enqueue_issue(request.app.state.arq_redis, payload, internal_id(tenant, public_id))
    return {"job_id": public_id, "conversation_id": body.conversation_id, "status": "queued"}


@router.get("/{job_id}")
async def query_job(job_id: str, request: Request, tenant: str = Depends(require_api_key)):
    data = await get_job_result(request.app.state.arq_redis, internal_id(tenant, job_id))
    return {**data, "job_id": job_id}
