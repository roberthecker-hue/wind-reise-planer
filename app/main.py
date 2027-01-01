from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import init_db
from app.routes import router

STATIC_DIR = Path(__file__).resolve().parent / "static"
BRAND_ASSETS_DIR = (
    Path(__file__).resolve().parent.parent / "frontend" / "assets" / "brand"
)


@asynccontextmanager
async def lifespan(_: FastAPI):
  init_db()
  yield


app = FastAPI(title="Wind & Travel Buddy API", lifespan=lifespan)
app.include_router(router)

if STATIC_DIR.is_dir():
  app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

if BRAND_ASSETS_DIR.is_dir():
  app.mount(
      "/assets/brand",
      StaticFiles(directory=BRAND_ASSETS_DIR),
      name="brand-assets",
  )


@app.get("/", include_in_schema=False)
def serve_frontend():
  index_path = STATIC_DIR / "index.html"
  return FileResponse(index_path)