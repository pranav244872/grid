import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app import db, ws
from app.routes import admin, alerts, auth, cart, chat, products, search, session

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
for r in (auth, products, cart, search, session, alerts, chat, admin):
    app.include_router(r.router, prefix="/api")


@app.on_event("startup")
async def on_startup():
    import asyncio
    db.init_db()
    ws.manager.set_loop(asyncio.get_running_loop())
    asyncio.create_task(_background_sweep())


async def _background_sweep() -> None:
    """Every 60s: resolve stale open interventions (600s inactivity rule) and
    fire due price-drop alerts — DB-backed, so restarts don't strand rows."""
    import asyncio
    from app import decision
    while True:
        await asyncio.sleep(60)
        try:
            fired = decision.run_sweep()
            for a in fired:
                ws.manager.notify_session_sync(a["session_id"], {
                    "kind": "price_alert",
                    "sku_id": a["sku_id"], "title": a["title"],
                    "target_price_inr": a["target_price_inr"],
                    "new_price_inr": a["new_price_inr"],
                })
        except Exception as e:  # never let the sweep kill the server
            import logging
            logging.getLogger("sweep").exception("sweep failed: %s", e)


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
