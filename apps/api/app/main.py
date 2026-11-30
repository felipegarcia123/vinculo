import re

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.loyalty import router as loyalty_router
from app.api.merchants import router as merchants_router
from app.core.config import settings

app = FastAPI(title="Vínculo API", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True, allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"])

public = APIRouter()


@public.get("/health")
def health():
    return {"status": "ok", "product": "vinculo"}


app.include_router(public, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(loyalty_router, prefix="/api/v1")
app.include_router(merchants_router, prefix="/api/v1")

ALLOWED_DEMO_API_EXACT = {
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/loyalty/demo/cashier/config"),
    ("POST", "/api/v1/loyalty/demo/cashier/purchase"),
    ("POST", "/api/v1/loyalty/qr"),
    ("POST", "/api/v1/loyalty/qr/redemption/consume"),
    ("GET", "/api/v1/loyalty/me"),
    ("GET", "/api/v1/loyalty/accounts"),
    ("GET", "/api/v1/loyalty/cashier/context"),
    ("GET", "/api/v1/loyalty/owner/context"),
    ("GET", "/api/v1/loyalty/owner/members"),
    ("GET", "/api/v1/merchants"),
    ("GET", "/api/v1/loyalty/analytics"),
    ("GET", "/api/v1/loyalty/intelligence"),
    ("POST", "/api/v1/loyalty/intelligence/copilot"),
    ("POST", "/api/v1/loyalty/insights/explain"),
    ("GET", "/api/v1/loyalty/program"),
    ("PUT", "/api/v1/loyalty/program"),
}

_UUID_PATH = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
ALLOWED_DEMO_API_SCOPED = (
    ("GET", re.compile(rf"/api/v1/merchants/{_UUID_PATH}")),
    ("POST", re.compile(rf"/api/v1/merchants/{_UUID_PATH}/programs/{_UUID_PATH}/join")),
    ("GET", re.compile(rf"/api/v1/loyalty/accounts/{_UUID_PATH}")),
    ("POST", re.compile(rf"/api/v1/loyalty/accounts/{_UUID_PATH}/qr")),
)


def _dispatched_path(request: Request) -> str:
    """Match the path used by Starlette's router, including ASGI root_path."""
    path = request.scope["path"]
    root_path = request.scope.get("root_path", "")
    if root_path and (path == root_path or path.startswith(f"{root_path}/")):
        return path[len(root_path):]
    return path


@app.middleware("http")
async def restrict_demo_surface(request: Request, call_next):
    path = _dispatched_path(request)
    if settings.vinculo_demo_only and path.startswith("/api/"):
        method = request.method.upper()
        if method == "OPTIONS" and request.headers.get("origin"):
            method = request.headers.get("access-control-request-method", "").upper()
        key = (method, path.rstrip("/") or "/")
        if key not in ALLOWED_DEMO_API_EXACT and not any(
            method == allowed_method and pattern.fullmatch(key[1])
            for allowed_method, pattern in ALLOWED_DEMO_API_SCOPED
        ):
            return JSONResponse(status_code=404, content={"detail": "Ruta no disponible en Vínculo"},
                                headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    if path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response
