"""匿名 Cookie 身份与 CORS 配置测试。"""

from __future__ import annotations

import unittest
import uuid

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from shared.identity import (
    COOKIE_NAME,
    IdentityMiddleware,
    add_cors_middleware,
    get_cors_origins,
    get_user_id,
    normalize_user_id,
    router as identity_router,
)


def _build_app(claim_legacy=None, cookie_secure: bool | None = False) -> FastAPI:
    app = FastAPI()
    app.add_middleware(
        IdentityMiddleware,
        claim_legacy=claim_legacy,
        cookie_secure=cookie_secure,
    )
    add_cors_middleware(app)
    app.include_router(identity_router, prefix="/api/v1")

    @app.get("/whoami")
    async def whoami(user_id: str = Depends(get_user_id)):
        return {"user_id": user_id}

    return app


def _cookie_value(response) -> str:
    header = response.headers.get("set-cookie", "")
    for part in header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE_NAME:
            return value
    return ""


class IdentityMiddlewareTests(unittest.TestCase):
    def test_missing_cookie_issues_valid_cookie(self):
        client = TestClient(_build_app())
        response = client.get("/api/v1/identity")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True})
        header = response.headers["set-cookie"]
        value = _cookie_value(response)
        self.assertEqual(str(uuid.UUID(value)), value)
        self.assertIn("HttpOnly", header)
        self.assertIn("Path=/", header)
        self.assertIn("SameSite=Lax", header)
        self.assertIn("Max-Age=31536000", header)
        self.assertNotIn("Secure", header)
        # 同一客户端后续请求复用已下发 Cookie，不再重复 Set-Cookie
        second = client.get("/whoami")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["user_id"], value)
        self.assertNotIn("set-cookie", second.headers)

    def test_invalid_cookie_is_replaced(self):
        client = TestClient(_build_app())
        client.cookies.set(COOKIE_NAME, "not-a-uuid")
        response = client.get("/whoami")
        self.assertEqual(response.status_code, 200)
        new_value = response.json()["user_id"]
        self.assertEqual(str(uuid.UUID(new_value)), new_value)
        self.assertNotEqual(new_value, "not-a-uuid")
        self.assertEqual(_cookie_value(response), new_value)

    def test_valid_cookie_is_reused(self):
        uid = str(uuid.uuid4())
        client = TestClient(_build_app())
        client.cookies.set(COOKIE_NAME, uid)
        response = client.get("/whoami")
        self.assertEqual(response.json()["user_id"], uid)
        self.assertNotIn("set-cookie", response.headers)

    def test_cookie_secure_flag(self):
        client = TestClient(_build_app(cookie_secure=True))
        response = client.get("/api/v1/identity")
        self.assertIn("Secure", response.headers["set-cookie"])

    def test_claim_legacy_called_once_per_middleware(self):
        claimed: list[str] = []

        def claim(user_id: str) -> int:
            claimed.append(user_id)
            return 2

        app = _build_app(claim_legacy=claim)
        with TestClient(app) as client_a, TestClient(app) as client_b:
            first = client_a.get("/whoami").json()["user_id"]
            second = client_b.get("/whoami").json()["user_id"]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0], first)
        self.assertNotEqual(first, second)

    def test_claim_legacy_failure_does_not_block_request(self):
        attempts = {"count": 0}

        def claim(user_id: str) -> int:
            attempts["count"] += 1
            raise RuntimeError("db down")

        client = TestClient(_build_app(claim_legacy=claim))
        response = client.get("/whoami")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(attempts["count"], 1)

    def test_normalize_user_id(self):
        uid = str(uuid.uuid4())
        self.assertEqual(normalize_user_id(uid), uid)
        self.assertEqual(normalize_user_id(f"  {uid}  "), uid)
        self.assertIsNone(normalize_user_id("bad"))
        self.assertIsNone(normalize_user_id(None))
        self.assertIsNone(normalize_user_id(""))

    def test_identity_requires_middleware(self):
        app = FastAPI()

        @app.get("/whoami")
        async def whoami(user_id: str = Depends(get_user_id)):
            return {"user_id": user_id}

        response = TestClient(app).get("/whoami")
        self.assertEqual(response.status_code, 401)


class CorsTests(unittest.TestCase):
    def test_default_and_env_origins(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"CORS_ORIGINS": ""}):
            origins = get_cors_origins()
        self.assertIn("http://localhost:3000", origins)
        self.assertIn("http://127.0.0.1:8002", origins)
        with mock.patch.dict(
            os.environ, {"CORS_ORIGINS": "http://a.example/, http://b.example"}
        ):
            self.assertEqual(
                get_cors_origins(), ["http://a.example", "http://b.example"]
            )

    def test_allowed_origin_with_credentials(self):
        client = TestClient(_build_app())
        response = client.get(
            "/api/v1/identity", headers={"Origin": "http://localhost:3000"}
        )
        self.assertEqual(
            response.headers.get("access-control-allow-origin"),
            "http://localhost:3000",
        )
        self.assertEqual(
            response.headers.get("access-control-allow-credentials"), "true"
        )
        # 首次请求同时下发身份 Cookie，跨端口共享依赖 credentials
        self.assertIn(COOKIE_NAME, response.headers.get("set-cookie", ""))

    def test_disallowed_origin_has_no_allow_header(self):
        client = TestClient(_build_app())
        response = client.get(
            "/api/v1/identity", headers={"Origin": "http://evil.example"}
        )
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_preflight_request(self):
        client = TestClient(_build_app())
        response = client.options(
            "/api/v1/identity",
            headers={
                "Origin": "http://127.0.0.1:8001",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers.get("access-control-allow-origin"),
            "http://127.0.0.1:8001",
        )
        self.assertIn("POST", response.headers.get("access-control-allow-methods", ""))
        self.assertIn(
            "content-type", response.headers.get("access-control-allow-headers", "").lower()
        )


if __name__ == "__main__":
    unittest.main()
