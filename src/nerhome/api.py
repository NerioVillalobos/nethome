"""Authenticated loopback API; status and discovery only."""

from dataclasses import asdict
from hmac import compare_digest
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import ConfigurationError, Settings
from .controller import DeviceStatus, DeviceUnavailable, get_status
from .discovery import DiscoveryReport, discover

PORT = 8765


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

    app = FastAPI(
        title="NerHome local API",
        version="0.2.0",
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

    def read(operation):
        if not busy.acquire(blocking=False):
            raise HTTPException(409, "Another local device query is in progress.")
        try:
            return asdict(operation(settings))
        except DeviceUnavailable as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception:
            raise HTTPException(503, "Local device query failed.") from None
        finally:
            busy.release()

    @app.get("/health")
    def health():
        return {"service": "nerhome", "mode": "read-only"}

    @app.get("/v1/discover", response_model=DiscoveryReport)
    def discovery():
        return read(discover)

    @app.get("/v1/status", response_model=DeviceStatus)
    def status():
        return read(get_status)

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
