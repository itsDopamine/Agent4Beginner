"""百炼客户端：接口返回登录失效时调用独立刷新脚本并重试的测试。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import httpx

from app.infrastructure.bailian.client import REFRESH_SCRIPT_PATH, BailianClient
from tests.helpers import TempDirMixin

REF = "session-ref-1"
GATEWAY = "https://bailian-cs.console.aliyun.com"
CONSOLE_KEY = json.dumps(
    ["cn-beijing", "domestic", None, GATEWAY], separators=(",", ":")
)


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload


class BailianScriptRefreshTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.config_dir = self.make_temp_dir()
        self.oauth_dir = self.config_dir / "oauth"
        self.oauth_dir.mkdir()
        self.session_path = self.oauth_dir / f"{REF}.json"
        config = {
            "access_token": "legacy-access",
            "console_site": "domestic",
            "console_region": "cn-beijing",
            "aliyun_oauth": {
                "client_id": "client-1",
                "session_ref": REF,
                "console_region": "cn-beijing",
                "console_site": "domestic",
                "console_gateway": GATEWAY,
            },
        }
        (self.config_dir / "config.json").write_text(
            json.dumps(config), encoding="utf-8"
        )
        session = {
            "reference": REF,
            "session": {
                "consoleTokens": {CONSOLE_KEY: {"token": "old-token"}},
            },
        }
        self.session_path.write_text(json.dumps(session), encoding="utf-8")
        env_patch = mock.patch.dict(
            os.environ,
            {
                "BAILIAN_CONSOLE_TOKEN": "",
                "BAILIAN_ACCESS_KEY_ID": "",
                "BAILIAN_ACCESS_KEY_SECRET": "",
                "OSS_ACCESS_KEY_ID": "",
                "OSS_ACCESS_KEY_SECRET": "",
            },
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def _write_console_token(self, token: str) -> None:
        doc = json.loads(self.session_path.read_text(encoding="utf-8"))
        doc["session"]["consoleTokens"] = {CONSOLE_KEY: {"token": token}}
        self.session_path.write_text(json.dumps(doc), encoding="utf-8")

    def _read_console_token(self) -> str:
        doc = json.loads(self.session_path.read_text(encoding="utf-8"))
        return doc["session"]["consoleTokens"][CONSOLE_KEY]["token"]

    def _client(self) -> BailianClient:
        return BailianClient(cli_config_dir=str(self.config_dir))

    def test_refresh_script_exists(self):
        self.assertTrue(os.path.isfile(REFRESH_SCRIPT_PATH))

    def test_login_error_runs_script_and_retries_with_new_token(self):
        console_tokens: list[str] = []

        def fake_post(url: str, **kwargs):
            self.assertTrue(url.endswith("/cli/api.json"))
            auth = kwargs["headers"]["Authorization"]
            console_tokens.append(auth)
            if auth == "Bearer old-token":
                return FakeResponse(
                    {"data": {"success": False, "errorCode": "BailianGateway.Login.NotLoggedIn"}}
                )
            if auth == "Bearer new-token":
                return FakeResponse({"data": {"success": True, "value": 7}})
            raise AssertionError(f"unexpected auth: {auth}")

        def fake_run(cmd, **kwargs):
            self.assertEqual(cmd[0], sys.executable)
            self.assertIn("refresh_bailian_token.py", cmd[1])
            self.assertEqual(cmd[2], "--skip-probe")
            self.assertEqual(kwargs["env"]["BAILIAN_CONFIG_DIR"], str(self.config_dir))
            self._write_console_token("new-token")
            return subprocess.CompletedProcess(cmd, 0, stdout="[ok] refreshed", stderr="")

        with mock.patch.object(httpx.Client, "post", side_effect=fake_post), mock.patch.object(
            subprocess, "run", side_effect=fake_run
        ) as run_mock:
            inner = self._client()._console("test.api", {"k": "v"})

        self.assertEqual(inner["value"], 7)
        self.assertEqual(console_tokens, ["Bearer old-token", "Bearer new-token"])
        run_mock.assert_called_once()
        self.assertEqual(self._read_console_token(), "new-token")

    def test_script_failure_reports_error_and_does_not_retry(self):
        console_tokens: list[str] = []

        def fake_post(url: str, **kwargs):
            console_tokens.append(kwargs["headers"]["Authorization"])
            return FakeResponse(
                {"data": {"success": False, "errorCode": "BailianGateway.Login.NotLoggedIn"}}
            )

        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="[err] OAuth 失败: invalid_grant"
            )

        with mock.patch.object(httpx.Client, "post", side_effect=fake_post), mock.patch.object(
            subprocess, "run", side_effect=fake_run
        ):
            with self.assertRaises(RuntimeError) as raised:
                self._client()._console("test.api", {})

        message = str(raised.exception)
        self.assertIn("BailianGateway.Login.NotLoggedIn", message)
        self.assertIn("自动刷新失败", message)
        self.assertIn("invalid_grant", message)
        self.assertEqual(console_tokens, ["Bearer old-token"])

    def test_non_login_error_does_not_run_script(self):
        def fake_post(url: str, **kwargs):
            return FakeResponse(
                {"data": {"success": False, "errorCode": "BailianGateway.Team.NotAuthorised"}}
            )

        with mock.patch.object(httpx.Client, "post", side_effect=fake_post), mock.patch.object(
            subprocess, "run"
        ) as run_mock:
            with self.assertRaises(RuntimeError) as raised:
                self._client()._console("test.api", {})

        self.assertIn("Team.NotAuthorised", str(raised.exception))
        run_mock.assert_not_called()

    def test_missing_initial_token_triggers_script(self):
        config = json.loads((self.config_dir / "config.json").read_text(encoding="utf-8"))
        config.pop("access_token", None)
        (self.config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        doc = json.loads(self.session_path.read_text(encoding="utf-8"))
        doc["session"].pop("consoleTokens", None)
        self.session_path.write_text(json.dumps(doc), encoding="utf-8")

        def fake_post(url: str, **kwargs):
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer new-token")
            return FakeResponse({"data": {"success": True, "value": 9}})

        def fake_run(cmd, **kwargs):
            self._write_console_token("new-token")
            return subprocess.CompletedProcess(cmd, 0, stdout="[ok] refreshed", stderr="")

        with mock.patch.object(httpx.Client, "post", side_effect=fake_post), mock.patch.object(
            subprocess, "run", side_effect=fake_run
        ) as run_mock:
            inner = self._client()._console("test.api", {})

        self.assertEqual(inner["value"], 9)
        run_mock.assert_called_once()


class ModelServiceClientReuseTests(unittest.TestCase):
    """回归：模型列表服务必须复用同一个百炼客户端，否则连接池形同虚设。"""

    def test_client_is_process_singleton(self):
        from app.services import models as models_service

        original = models_service._bailian_client
        models_service._bailian_client = None
        self.addCleanup(setattr, models_service, "_bailian_client", original)

        first = models_service._get_bailian_client()
        self.assertIs(first, models_service._get_bailian_client())
        self.assertIsNone(first._http)  # 连接池按需创建，不在构造时握手


if __name__ == "__main__":
    unittest.main()
