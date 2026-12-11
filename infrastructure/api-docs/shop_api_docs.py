"""Opt-in local API reference. Service authorization remains in the application."""
import hmac
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.responses import FileResponse, JSONResponse

ASSETS = {
    "swagger-ui-bundle.js": "text/javascript",
    "swagger-ui.css": "text/css",
    "redoc.standalone.js": "text/javascript",
    "shop-docs.svg": "image/svg+xml",
}
HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; worker-src blob:; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    ),
}


def install_documentation(app: FastAPI) -> None:
    # Register no public routes unless the operator deliberately enables documentation.
    if os.environ.get("SHOP_API_DOCS_ENABLED") != "1":
        return
    expected = os.environ.get("SHOP_API_DOCS_PASSWORD", "").encode()
    if len(expected) < 32:
        raise RuntimeError("API documentation requires a dedicated 32-character password")
    basic = HTTPBasic(auto_error=False, realm="JebicksonShop developer reference")
    assets = Path(os.environ.get("SHOP_API_DOCS_ASSETS", "/api-docs-assets"))

    def verified(credentials: HTTPBasicCredentials | None = Depends(basic)) -> None:
        username = credentials.username.encode() if credentials else b""
        password = credentials.password.encode() if credentials else b""
        valid_name = hmac.compare_digest(username, b"docs")
        valid_password = hmac.compare_digest(password, expected)
        if not (valid_name and valid_password):
            raise HTTPException(401, "Developer documentation authentication required.", headers={
                "WWW-Authenticate": 'Basic realm="JebicksonShop developer reference"',
                "Cache-Control": "private, no-store",
            })

    def protected_url(path: str) -> str:
        return "/docs-assets/" + path

    @app.get("/openapi.json", include_in_schema=False, dependencies=[Depends(verified)])
    async def schema() -> Response:
        return JSONResponse(app.openapi(), headers=HEADERS)

    @app.get("/docs", include_in_schema=False, dependencies=[Depends(verified)])
    async def swagger() -> Response:
        response = get_swagger_ui_html(
            openapi_url="/openapi.json", title=app.title + " · Swagger UI",
            swagger_js_url=protected_url("swagger-ui-bundle.js"), swagger_css_url=protected_url("swagger-ui.css"),
            swagger_favicon_url=protected_url("shop-docs.svg"),
            swagger_ui_parameters={"supportedSubmitMethods": [], "validatorUrl": None, "persistAuthorization": False},
        )
        response.headers.update(HEADERS)
        return response

    @app.get("/redoc", include_in_schema=False, dependencies=[Depends(verified)])
    async def redoc() -> Response:
        response = get_redoc_html(openapi_url="/openapi.json", title=app.title + " · ReDoc",
                                  redoc_js_url=protected_url("redoc.standalone.js"),
                                  redoc_favicon_url=protected_url("shop-docs.svg"), with_google_fonts=False)
        response.headers.update(HEADERS)
        return response

    @app.get("/docs-assets/{name}", include_in_schema=False, dependencies=[Depends(verified)])
    async def documentation_asset(name: str) -> Response:
        if name not in ASSETS or not (assets / name).is_file():
            raise HTTPException(404, "Documentation asset unavailable.", headers={"Cache-Control": "private, no-store"})
        return FileResponse(assets / name, media_type=ASSETS[name], headers=HEADERS)
