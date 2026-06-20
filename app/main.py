from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.app_context import settings
from app.controllers import auth, dashboard, gmail, health, organizer, review

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")

app.include_router(health.router)
app.include_router(dashboard.router)
app.include_router(gmail.router)
app.include_router(organizer.router)
app.include_router(review.router)
app.include_router(auth.router)
