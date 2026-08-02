import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app import db, ws
from app.routes import admin, auth, cart, products, search, session

STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")

app = FastAPI(title="CartFlip Storefront Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ws.router)
for r in (auth, products, cart, search, session, admin):
    app.include_router(r.router, prefix="/api")


@app.on_event("startup")
async def on_startup():
    import asyncio
    db.init_db()
    ws.manager.set_loop(asyncio.get_running_loop())


if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")
    
    product_img_dir = os.path.join(STATIC_DIR, "product_images")
    if os.path.isdir(product_img_dir):
        app.mount("/product_images", StaticFiles(directory=product_img_dir), name="product_images")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("product_images/"):
            return {"detail": "Not found"}
        return FileResponse(
            os.path.join(STATIC_DIR, "index.html"),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
        )
