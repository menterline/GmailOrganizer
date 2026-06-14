from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings

settings = get_settings()
templates = Jinja2Templates(directory=str(settings.templates_dir))

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "app_name": settings.app_name,
            "gmail_connected": False,
            "account_email": None,
            "connection_message": "Gmail is not connected yet.",
            "actions": [
                {
                    "title": "Organize inbox",
                    "description": "Scan message metadata and review label suggestions.",
                    "enabled": False,
                },
                {
                    "title": "Did I miss anything?",
                    "description": "Find messages that may need attention.",
                    "enabled": False,
                },
            ],
        },
    )
