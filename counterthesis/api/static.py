"""The browser app: files from ``counterthesis/web`` for every path that is not the API.

Installed as the router's fallback, so any API route (including ones the
commercial package adds) wins over it. A path that names no file gets the app
shell, ``index.html``, which lets the app own its URLs.
"""

from __future__ import annotations

import os
from html import escape
from pathlib import Path, PurePosixPath

from starlette.exceptions import HTTPException
from starlette.responses import HTMLResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from counterthesis import BRAND_NAME
from counterthesis.notices import DISCLAIMER_SHORT

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
INDEX_FILE = "index.html"

REVALIDATE = "no-cache"
LONG_LIVED = "public, max-age=31536000, immutable"
FONT_SUFFIXES = frozenset({".woff2", ".woff", ".ttf", ".otf"})

# Set explicitly: the platform's own table can be wrong (Windows may list .js
# as text/plain, which a browser refuses to run as a module).
MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}

# Shown when the web directory has no index.html. No inline style or script:
# the Content-Security-Policy would block them.
PLACEHOLDER_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(BRAND_NAME)}</title>
</head>
<body>
<main>
<h1>{escape(BRAND_NAME)}</h1>
<p>The server is running, but the browser app is missing from this installation.</p>
<p>The HTTP API still answers under <a href="/api/health">/api</a>.
Reinstall {escape(BRAND_NAME)} to restore the app.</p>
<p><small>{escape(DISCLAIMER_SHORT)}</small></p>
</main>
</body>
</html>
"""


class WebApp(StaticFiles):
    def __init__(self, directory: Path = WEB_DIR) -> None:
        super().__init__(directory=str(directory), check_dir=False)

    async def check_config(self) -> None:
        """A missing web directory is not an error here: the placeholder page is served."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        route = PurePosixPath(path.replace(os.sep, "/"))
        if route.parts[:1] == ("api",) or any(part.startswith(".") for part in route.parts):
            # The API answers for itself, and hidden files are never served.
            raise HTTPException(status_code=404)
        if scope["method"] not in ("GET", "HEAD"):
            raise HTTPException(status_code=405, headers={"Allow": "GET, HEAD"})
        suffix = route.suffix.lower()
        if route.parts:
            try:
                response = await super().get_response(path, scope)
            except HTTPException as exc:
                # 401 is the base class's answer for a file it may not read.
                if exc.status_code not in (401, 404):
                    raise
                if suffix:
                    # A missing file stays a 404; any other path belongs to the app.
                    raise HTTPException(status_code=404) from None
            else:
                return _prepared(response, suffix)
        return _prepared(await self._app_shell(scope), ".html")

    async def _app_shell(self, scope: Scope) -> Response:
        try:
            return await super().get_response(INDEX_FILE, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return HTMLResponse(PLACEHOLDER_PAGE)


def _prepared(response: Response, suffix: str) -> Response:
    """Set the caching policy and, for a file, a media type browsers accept."""
    response.headers["Cache-Control"] = LONG_LIVED if suffix in FONT_SUFFIXES else REVALIDATE
    media_type = MEDIA_TYPES.get(suffix)
    if media_type and response.status_code == 200:
        response.headers["Content-Type"] = media_type
    return response
