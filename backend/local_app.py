"""Serve the built web app and the API with one local process."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from main import create_app

WEB_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"


def create_local_app(web_dir: Path = WEB_DIR):
    index = web_dir / "index.html"
    assets = web_dir / "assets"
    if not index.is_file() or not assets.is_dir():
        raise RuntimeError("The built web app is missing. Run npm run build in frontend first.")

    app = create_app()
    app.mount("/assets", StaticFiles(directory=assets), name="web-assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_page(path: str):
        # Leave missing API routes as API errors, including during frontend updates.
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
