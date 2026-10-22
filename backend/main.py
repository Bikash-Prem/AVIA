"""
AERIS ground-station backend: website, mission API and the signed vehicle link.

Only the files the website needs are served. The project folder (backend/.env, data,
.git, node_modules, legacy/) is never reachable over HTTP.
"""

import logging
import re
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from api.routes import aeris, missions
from config.settings import settings
from services.drone_link import drone_link
from websocket import handlers

logging.basicConfig(level=settings.log_level, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class _RedactTokens(logging.Filter):
    """Access logs include query strings; never write the vehicle link token to disk or console."""
    pattern = re.compile(r"(token=)[^&\s\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            record.args = tuple(self.pattern.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        record.msg = self.pattern.sub(r"\1***", str(record.msg))
        return True


for name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(name).addFilter(_RedactTokens())

# API docs list every endpoint; keep them off unless explicitly enabled for development.
app = FastAPI(title=settings.api_title, version=settings.api_version, description=settings.api_description,
              docs_url="/docs" if settings.expose_api_docs else None,
              redoc_url=None, openapi_url="/openapi.json" if settings.expose_api_docs else None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in settings.cors_origins if o != "null"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' ws: wss:; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"  # approve/abort buttons must never be clickjacked
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = CSP
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(missions.router)
app.include_router(aeris.router)
app.include_router(handlers.router)

# ---------------------------------------------------------------- website (explicit whitelist)
SITE = Path(__file__).resolve().parent.parent
PAGES = {p.name for p in SITE.glob("*.html")}
for folder in ("scripts", "styles", "vendor"):
    app.mount(f"/{folder}", StaticFiles(directory=SITE / folder), name=folder)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/index.html")


@app.get("/{page}", include_in_schema=False)
async def page(page: str):
    if page not in PAGES:
        raise HTTPException(404, "Not found")
    return FileResponse(SITE / page)


@app.on_event("shutdown")
async def shutdown() -> None:
    drone_link.save()


if __name__ == "__main__":
    logger.info("Starting AERIS backend on %s:%s", settings.host, settings.port)
    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=settings.reload,
                workers=settings.workers, log_level=settings.log_level.lower())
