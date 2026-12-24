import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger(__name__)


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "documind-backend"


class Readiness(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["ok", "unavailable"]]


@router.get("/live", response_model=Liveness)
async def live() -> Liveness:
    return Liveness()


async def check_database(request: Request) -> None:
    async with request.app.state.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def check_redis(request: Request) -> None:
    if not await request.app.state.redis.ping():
        raise ConnectionError("Redis ping failed")


@router.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
async def ready(request: Request, response: Response) -> Readiness:
    async def probe(
        name: str, operation: Callable[[Request], Awaitable[None]]
    ) -> tuple[str, Literal["ok", "unavailable"]]:
        try:
            async with asyncio.timeout(4):
                await operation(request)
            return name, "ok"
        except Exception as exc:
            logger.warning(
                "dependency_unavailable",
                extra={"error_type": type(exc).__name__, "request_id": request.state.request_id},
            )
            return name, "unavailable"

    checks = dict(
        await asyncio.gather(probe("postgres", check_database), probe("redis", check_redis))
    )
    healthy = all(value == "ok" for value in checks.values())
    response.status_code = 200 if healthy else 503
    response.headers["Cache-Control"] = "no-store"
    return Readiness(status="ok" if healthy else "degraded", checks=checks)
