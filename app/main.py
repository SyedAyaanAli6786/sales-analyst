"""FastAPI app: the JSON API under /api plus the static single-page UI. Identity is mocked (the client sends a user_id)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from access.policy import UnknownUser
from app import api

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Sales Analyst")
app.include_router(api.router)
app.add_exception_handler(UnknownUser, api.unknown_user_handler)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
