import logging
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app import models  # noqa: F401  (register tables)
from app.database import Base, SessionLocal, engine
from app.routers import ai as ai_router, assistant as assistant_router, districts, forecast_api, ml, places, readings, sources, weather


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Simple schema bootstrap for the course project; production would use Alembic migrations.
    Base.metadata.create_all(bind=engine)
    yield


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("smogroute")

app = FastAPI(
    title="SmogRoute API",
    version="1.0.0",
    description="Hourly PM2.5 and weather per Almaty district, forecasts, and go/wait/avoid advice. Decision support only.",
    lifespan=lifespan,
)
app.include_router(districts.router)
app.include_router(readings.router)
app.include_router(weather.router)
app.include_router(forecast_api.router)
app.include_router(places.router)
app.include_router(sources.router)
app.include_router(ml.router)
app.include_router(ai_router.router)
app.include_router(assistant_router.router)

@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """Return the error type and message as JSON, and write the full traceback to the container log."""
    log.error("unhandled error on %s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}", "path": request.url.path})


STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def frontend():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", tags=["ops"])
def health():
    """Used by the Docker healthcheck: confirms the API can reach the database."""
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}
