"""Authenticated loopback API; mutations require explicit local opt-in."""

from dataclasses import asdict
from hmac import compare_digest
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import ConfigurationError, Settings
from .controller import DeviceStatus, DeviceUnavailable, get_status
from .discovery import DiscoveryReport, discover
from .control import ControlDisabled, ControlResult, ControlUnconfirmed, media_command, require_control, set_muted, set_volume

PORT = 8765


class VolumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    percent: StrictInt = Field(ge=0, le=100)


class MuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    muted: StrictBool


def create_app(settings: Settings) -> FastAPI:
    token = settings.api_token
    if not token or len(token) < 32 or not token.isascii() or not all(
        ch.isalnum() or ch in "-_" for ch in token
    ):
        raise ConfigurationError("API token must contain at least 32 URL-safe ASCII characters.")

    bearer = HTTPBearer(auto_error=False)

    def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
        if credentials is None or not compare_digest(
            credentials.credentials.encode("utf-8"), token.encode("ascii"),
        ):
            raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})

    def control_enabled() -> None:
        try:
            require_control(settings)
        except ControlDisabled as exc:
            raise HTTPException(403, str(exc)) from None

    app = FastAPI(
        title="NerHome local API",
        version="0.3.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(authenticate)],
    )
    busy = Lock()

    @app.middleware("http")
    async def no_cache(request, call_next):
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"detail": "Invalid request body."}, status_code=422)

    def execute(operation, *args):
        if not busy.acquire(blocking=False):
            raise HTTPException(409, "Another local device query is in progress.")
        try:
            return asdict(operation(settings, *args))
        except ControlDisabled as exc:
            raise HTTPException(403, str(exc)) from None
        except ControlUnconfirmed as exc:
            raise HTTPException(503, str(exc)) from None
        except DeviceUnavailable as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception:
            raise HTTPException(503, "Local device query failed.") from None
        finally:
            busy.release()

    @app.get("/health")
    def health():
        return {"service": "nerhome", "mode": "control-enabled" if settings.allow_device_control else "read-only"}

    @app.get("/v1/discover", response_model=DiscoveryReport)
    def discovery():
        return execute(discover)

    @app.get("/v1/status", response_model=DeviceStatus)
    def status():
        return execute(get_status)

    @app.post("/v1/volume", response_model=ControlResult, dependencies=[Depends(control_enabled)])
    def volume(body: VolumeRequest):
        return execute(set_volume, body.percent)

    @app.post("/v1/mute", response_model=ControlResult, dependencies=[Depends(control_enabled)])
    def mute(body: MuteRequest):
        return execute(set_muted, body.muted)

    @app.post("/v1/media/pause", response_model=ControlResult, dependencies=[Depends(control_enabled)])
    def pause():
        return execute(media_command, "pause")

    @app.post("/v1/media/resume", response_model=ControlResult, dependencies=[Depends(control_enabled)])
    def resume():
        return execute(media_command, "resume")

    @app.post("/v1/media/stop", response_model=ControlResult, dependencies=[Depends(control_enabled)])
    def stop():
        return execute(media_command, "stop")

    @app.get("/openapi.json", include_in_schema=False)
    def schema():
        return app.openapi()

    return app


def serve(settings: Settings) -> None:
    """Always bind only to IPv4 loopback; no proxy, public interface or TLS tunnel."""
    import uvicorn

    app = create_app(settings)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=PORT,
        proxy_headers=False,
        access_log=False,
        log_level="critical",
    )
