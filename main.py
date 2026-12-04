import os
from datetime import datetime
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import RedirectResponse

import archiving
import automation
from api.data import data_router, ingest_router
from api.auth import router as auth_router, get_current_user
from api.presence import presence_ingest_router, presence_reader_router
from api.schedule import schedule_router

scheduler = BackgroundScheduler()
scheduler_started = False


@asynccontextmanager
async def lifespan(_: FastAPI):
    global scheduler_started
    if not scheduler_started:
        archiving.archive_hourly()
        archiving.archive_daily()
        scheduler.add_job(archiving.archive_hourly, "interval", minutes=60)
        scheduler.add_job(archiving.archive_daily, "interval", hours=24)
        scheduler.add_job(automation.update, "interval", seconds=60)
        # next_run_time=now: also poll once at startup (i.e. on deploy), not only after the first 30 min
        scheduler.add_job(automation.poll_camera_temps, "interval", minutes=30, next_run_time=datetime.now())
        scheduler.start()
        scheduler_started = True

    yield

    scheduler.shutdown()


app = FastAPI(
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    SessionMiddleware, secret_key=os.environ["SESSION_SECRET"],
    same_site="lax",
    max_age=8 * 60 * 60,
    https_only=True
)


# Make browsers revalidate the page and its assets on every load (cheap: unchanged
# files come back as a 304 via the ETag), so a deploy is never mixed with stale cached files.
@app.middleware("http")
async def no_stale_assets(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static") or path in ("/", "/login"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.include_router(auth_router)
app.include_router(ingest_router)
auth = [Depends(get_current_user)]
app.include_router(data_router, dependencies=auth)
app.include_router(presence_reader_router, dependencies=auth)
app.include_router(schedule_router, dependencies=auth)
app.include_router(presence_ingest_router)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/login")
def login_page(request: Request):
    if request.session.get("uid"):
        return RedirectResponse(url="/", status_code=303)
    return FileResponse("static/login.html")


@app.get("/")
def dash(request: Request):
    uid = request.session.get("uid")
    if not uid:
        return RedirectResponse(url="/login", status_code=303)
    return FileResponse("static/index.html")


@app.get("/health")
def root():
    return {
        "status": "running"
    }
