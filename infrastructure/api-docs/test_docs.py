import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from shop_api_docs import install_documentation


class DocumentationTests(IsolatedAsyncioTestCase):
    def app(self):
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.get("/internal/fixture")
        async def internal_fixture():
            return {"example": True}

        install_documentation(app)
        return app

    async def test_disabled_docs_have_no_http_route(self):
        with patch.dict(os.environ, {"SHOP_API_DOCS_ENABLED": "0"}):
            app = self.app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
            for path in ("/docs", "/redoc", "/openapi.json", "/docs-assets/swagger-ui.css", "/docs/oauth2-redirect"):
                self.assertEqual((await client.get(path)).status_code, 404)
        self.assertIn("/internal/fixture", app.openapi()["paths"])

    async def test_enabled_docs_require_the_dedicated_credential(self):
        password = secrets.token_hex(24)
        with TemporaryDirectory() as directory:
            (Path(directory) / "swagger-ui.css").write_text("/* fixture */", encoding="utf-8")
            with patch.dict(os.environ, {"SHOP_API_DOCS_ENABLED": "1", "SHOP_API_DOCS_PASSWORD": password,
                                         "SHOP_API_DOCS_ASSETS": directory}):
                app = self.app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
                paths = ("/docs", "/redoc", "/openapi.json", "/docs-assets/swagger-ui.css")
                for path in paths:
                    denied = await client.get(path)
                    self.assertEqual(denied.status_code, 401)
                    self.assertNotIn("internal/fixture", denied.text)
                    self.assertEqual((await client.get(path, auth=("admin", password))).status_code, 401)
                    allowed = await client.get(path, auth=("docs", password))
                    self.assertEqual(allowed.status_code, 200)
                    self.assertEqual(allowed.headers["cache-control"], "private, no-store")
                spec = await client.get("/openapi.json", auth=("docs", password))
                self.assertIn("/internal/fixture", spec.json()["paths"])
                swagger = await client.get("/docs", auth=("docs", password))
                self.assertIn('"supportedSubmitMethods": []', swagger.text)
                self.assertNotIn("https://cdn", swagger.text)
                self.assertEqual((await client.get("/docs-assets/settings.env", auth=("docs", password))).status_code, 404)

    def test_enabled_docs_refuse_an_unsafe_password(self):
        with patch.dict(os.environ, {"SHOP_API_DOCS_ENABLED": "1", "SHOP_API_DOCS_PASSWORD": "short"}):
            with self.assertRaisesRegex(RuntimeError, "dedicated"):
                self.app()
