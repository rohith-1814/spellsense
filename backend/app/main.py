import os
import time
from collections import defaultdict, deque
from threading import Lock
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .database import init_db
from .routes.correction import router as correction_router
from .routes.analytics import router as analytics_router
from .routes.custom_corrections import router as custom_corrections_router
from .routes.auth import router as auth_router
from .routes.feedback import router as feedback_router

app = FastAPI(title="SpellSense AI", version="1.0.0")
_rate_windows = defaultdict(deque)
_rate_lock = Lock()


@app.middleware("http")
async def protect_api(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > 65536:
                    return JSONResponse(status_code=413, content={"detail": "Request body is too large."})
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid content length."})

        client_ip = request.client.host if request.client else "unknown"
        is_auth = request.url.path in {"/api/auth/login", "/api/auth/register"}
        limit = 10 if is_auth else 120
        key = (client_ip, "auth" if is_auth else "api")
        now = time.monotonic()
        with _rate_lock:
            window = _rate_windows[key]
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= limit:
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": "60"},
                    content={"detail": "Too many requests. Please try again shortly."},
                )
            window.append(now)
            if len(_rate_windows) > 10000:
                expired = [entry for entry, times in _rate_windows.items() if not times or now - times[-1] >= 60]
                for entry in expired:
                    _rate_windows.pop(entry, None)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

allowed_origins = [
    "http://localhost:3000",
    "http://localhost:3002",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3002",
]

configured_origins = os.getenv("FRONTEND_ORIGIN", "")
for configured_origin in configured_origins.split(","):
    origin = configured_origin.strip().rstrip("/")
    if origin:
        if not origin.startswith(("http://", "https://")):
            origin = f"https://{origin}"
        allowed_origins.append(origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(correction_router, prefix="/api")
app.include_router(analytics_router, prefix="/api")
app.include_router(custom_corrections_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")

@app.on_event("startup")
def startup():
    init_db()

@app.get("/")
def root():
    return {
        "app": "SpellSense AI",
        "message": "SpellSense AI API is running",
        "version": "1.0.0",
        "status": "ok",
    }

@app.get("/health")
def health():
    return {
        "status": "ok",
        "app": "SpellSense AI",
        "version": "1.0.0",
        "engine": "fallback",
        "environment": os.getenv("ENVIRONMENT", "development"),
    }
