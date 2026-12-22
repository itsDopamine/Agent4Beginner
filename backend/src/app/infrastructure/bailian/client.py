"""百炼模型与免费额度查询客户端。

本模块只依赖 httpx / 标准库，凭证一律由调用方显式传入或通过通用环境变量提供，
不 import 任何业务模块，也不负责加载 .env（由宿主程序自行决定）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from typing import TypedDict
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.config import BACKEND_ROOT

CONSOLE_API = "zeldaEasy.bailian-commerce.freeTrial.queryFreeTierQuota"
TOKEN_HOST = "modelstudio.cn-beijing.aliyuncs.com"
TOKEN_PATH = "/modelstudio/cli/generateAccessToken"
TOKEN_ACTION = "GenerateCLIAccessToken"
TOKEN_VERSION = "2026-02-10"

# 刷新脚本在 backend/scripts/，与 app/ 包平级；用 BACKEND_ROOT 定位，不依赖
# 本文件在包内的层级深度（从 src/bailian/ 迁到 src/app/infrastructure/bailian/ 后
# 相对层级变化，故改用工程根基准）。
REFRESH_SCRIPT_PATH = os.path.normpath(
    os.path.join(str(BACKEND_ROOT), "scripts", "refresh_bailian_token.py")
)


def _is_login_error_code(code: object) -> bool:
    """识别控制台网关返回的登录失效错误（NotLogined / NotLoggedIn）。"""
    return isinstance(code, str) and "notlog" in code.lower()

# capability -> 展示用模型类型
CAPABILITY_TYPE_MAP: dict[str, str] = {
    "Reasoning": "Text",
    "TG": "Text",
    "VU": "Text",
    "IG": "Vision",
    "VG": "Vision",
    "Realtime-Omni": "Multimodal",
    "Multimodal-Omni": "Multimodal",
    "ASR": "Audio",
    "TTS": "Audio",
    "Voice-Replication": "Audio",
    "Realtime-Text-to-Speech": "Audio",
    "Realtime-Voice-Replication": "Audio",
    "Realtime-ASR": "Audio",
    "Realtime-Audio-Translate": "Audio",
    "ME": "Embedding",
    "TR": "Embedding",
}


class ModelRecord(TypedDict, total=False):
    model: str
    name: str
    description: str
    provider: str
    capabilities: list[str]
    type: str
    model_info: dict


class QuotaRecord(TypedDict, total=False):
    model: str
    type: str
    remaining: float
    total: float
    expires_at: int
    status: str
    usage_percent: float | None
    remaining_percent: float | None


def resolve_model_type(capabilities: list[str] | None) -> str:
    """按能力标签推断展示类型，未命中返回 '-'。"""
    for capability in capabilities or []:
        if capability in CAPABILITY_TYPE_MAP:
            return CAPABILITY_TYPE_MAP[capability]
    return "-"


def _api_origin(base_url: str) -> str:
    value = base_url.strip().rstrip("/")
    if not value:
        raise ValueError("缺少 base_url，请传入 DASHSCOPE_BASE_URL")
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        raise ValueError(f"base_url 格式无效: {value!r}")
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def _acs3_headers(
    access_key_id: str,
    access_key_secret: str,
    *,
    host: str,
    path: str,
    action: str,
    version: str,
    body: str = "",
) -> dict[str, str]:
    """按阿里云 ACS3-HMAC-SHA256 生成请求头。"""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    hashed_body = hashlib.sha256(body.encode()).hexdigest()
    headers = {
        "host": host,
        "x-acs-action": action,
        "x-acs-version": version,
        "x-acs-date": now,
        "x-acs-signature-nonce": str(uuid.uuid4()),
        "x-acs-content-sha256": hashed_body,
        "content-type": "application/json",
    }
    signed_keys = sorted(
        key
        for key in headers
        if key == "host" or key == "content-type" or key.startswith("x-acs-")
    )
    canonical_headers = "".join(f"{key}:{headers[key]}\n" for key in signed_keys)
    canonical_request = "\n".join(
        ["POST", path, "", canonical_headers, ";".join(signed_keys), hashed_body]
    )
    string_to_sign = (
        "ACS3-HMAC-SHA256\n"
        + hashlib.sha256(canonical_request.encode()).hexdigest()
    )
    signature = hmac.new(
        access_key_secret.encode(), string_to_sign.encode(), hashlib.sha256
    ).hexdigest()
    headers["authorization"] = (
        f"ACS3-HMAC-SHA256 Credential={access_key_id},"
        f"SignedHeaders={';'.join(signed_keys)},Signature={signature}"
    )
    return headers


class BailianClient:
    """百炼 API 客户端。

    Args:
        api_key: 模型 API Key，默认取 DASHSCOPE_API_KEY。
        base_url: 模型 API 域名，默认取 DASHSCOPE_BASE_URL。
        console_token: 控制台 token；省略时按 BAILIAN_CONSOLE_TOKEN、CLI OAuth
            会话、CLI 旧登录态、AK/SK 的顺序尝试获取。
        access_key_id / access_key_secret: 用于换取控制台 token 的阿里云 AK/SK，
            默认取 BAILIAN_ACCESS_KEY_ID/SECRET，再回退 OSS_ACCESS_KEY_ID/SECRET。
        cli_config_dir: 百炼 CLI 配置目录，默认 ~/.bailian。
        region: 控制台网关地域，默认 cn-beijing。
        timeout: 请求超时秒数。
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        *,
        console_token: str | None = None,
        access_key_id: str | None = None,
        access_key_secret: str | None = None,
        cli_config_dir: str | None = None,
        region: str = "cn-beijing",
        timeout: float = 15.0,
    ) -> None:
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY", "")
        self.base_url = base_url or os.getenv("DASHSCOPE_BASE_URL", "")
        self.console_token = console_token
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret
        self.cli_config_dir = cli_config_dir or os.getenv("BAILIAN_CONFIG_DIR") or os.path.join(
            os.path.expanduser("~"), ".bailian"
        )
        self.region = region
        self.timeout = timeout
        self._http: httpx.Client | None = None

    @property
    def http(self) -> httpx.Client:
        """共享的 HTTP 客户端。

        模块级 httpx.get/post 每次都会新建连接（新的 TCP + TLS 握手），
        模型目录分页、控制台网关重试都会反复付出这个代价；这里复用连接池。
        """
        if self._http is None:
            self._http = httpx.Client(timeout=self.timeout)
        return self._http

    def close(self) -> None:
        """关闭连接池（进程退出或测试收尾时调用）。"""
        if self._http is not None:
            self._http.close()
            self._http = None

    # ---------- 模型目录 ----------
    def list_models(
        self,
        *,
        page_no: int = 1,
        page_size: int = 20,
        name: str | None = None,
        model: str | None = None,
        providers: list[str] | None = None,
        capabilities: list[str] | None = None,
        fetch_all: bool = False,
    ) -> list[ModelRecord]:
        """返回百炼平台可用模型目录。"""
        if not self.api_key:
            raise ValueError("缺少 api_key")
        url = f"{_api_origin(self.base_url)}/api/v1/models"
        headers = {"Authorization": f"Bearer {self.api_key}"}

        models: list[ModelRecord] = []
        current = page_no
        while True:
            params: list[tuple[str, str]] = [
                ("page_no", str(current)),
                ("page_size", str(page_size)),
            ]
            if name:
                params.append(("name", name))
            if model:
                params.append(("model", model))
            for provider in providers or []:
                params.append(("providers", provider))
            for capability in capabilities or []:
                params.append(("capabilities", capability))

            response = self.http.get(url, headers=headers, params=params)
            response.raise_for_status()
            data = response.json()
            if not data.get("success", True):
                raise RuntimeError(f"百炼返回错误: {data.get('message') or data}")

            output = data.get("output") or {}
            page_models = output.get("models") or []
            models.extend(page_models)

            if not fetch_all or not page_models:
                break
            if current * page_size >= output.get("total", 0):
                break
            current += 1
        return models

    # ---------- 控制台登录态 ----------
    def _cli_login(self) -> dict:
        path = os.path.join(self.cli_config_dir, "config.json")
        if not os.path.isfile(path):
            return {}
        with open(path, encoding="utf-8") as file:
            return json.load(file)

    def _exchange_token(self) -> str:
        key_id = self.access_key_id or os.getenv("BAILIAN_ACCESS_KEY_ID") or os.getenv(
            "OSS_ACCESS_KEY_ID"
        )
        key_secret = self.access_key_secret or os.getenv("BAILIAN_ACCESS_KEY_SECRET") or os.getenv(
            "OSS_ACCESS_KEY_SECRET"
        )
        if not key_id or not key_secret:
            raise ValueError(
                "无法获取控制台 token：请配置 console_token、CLI 登录态或阿里云 AK/SK"
            )
        headers = _acs3_headers(
            key_id,
            key_secret,
            host=TOKEN_HOST,
            path=TOKEN_PATH,
            action=TOKEN_ACTION,
            version=TOKEN_VERSION,
        )
        response = self.http.post(
            f"https://{TOKEN_HOST}{TOKEN_PATH}", headers=headers
        )
        payload = response.json()
        token = payload.get("cliAccessToken")
        if not token:
            denied = payload.get("AccessDeniedDetail") or {}
            raise RuntimeError(f"换取控制台 token 失败: {denied.get('AuthAction') or payload}")
        return token

    def _oauth_console_token(self, login: dict) -> str:
        """读取新版 CLI OAuth 登录写入的控制台 token。

        OAuth 会话存放在 oauth/<session_ref>.json，config.json 的 access_token
        可能是上一次登录遗留的旧值，因此优先使用会话中的 token。
        """
        oauth = login.get("aliyun_oauth") or {}
        ref = oauth.get("session_ref")
        if not ref:
            return ""
        path = os.path.join(self.cli_config_dir, "oauth", f"{ref}.json")
        if not os.path.isfile(path):
            return ""
        try:
            with open(path, encoding="utf-8") as file:
                session = json.load(file).get("session") or {}
        except (OSError, ValueError):
            return ""

        region = oauth.get("console_region") or login.get("console_region") or self.region
        site = login.get("console_site") or "domestic"
        fallback = ""
        for key, value in (session.get("consoleTokens") or {}).items():
            token = value.get("token") if isinstance(value, dict) else None
            if not token:
                continue
            fallback = fallback or token
            try:
                entry = json.loads(key)
            except (TypeError, ValueError):
                continue
            if len(entry) >= 2 and entry[0] == region and entry[1] == site:
                return token
        return fallback

    def _resolve_console_token(self) -> str:
        login = self._cli_login()
        return (
            self.console_token
            or os.getenv("BAILIAN_CONSOLE_TOKEN", "")
            or self._oauth_console_token(login)
            or login.get("access_token", "")
            or self._exchange_token()
        )

    def _refresh_console_token_by_script(self) -> tuple[str, str]:
        """调用独立刷新脚本，返回 (新的 Console Token, 错误信息)。

        刷新逻辑全部在 scripts/refresh_bailian_token.py 中，本客户端只负责在接口
        返回登录失效时触发脚本并重试。
        """
        if not os.path.isfile(REFRESH_SCRIPT_PATH):
            return "", f"未找到刷新脚本: {REFRESH_SCRIPT_PATH}"
        env = os.environ.copy()
        env["BAILIAN_CONFIG_DIR"] = self.cli_config_dir
        try:
            completed = subprocess.run(
                [sys.executable, REFRESH_SCRIPT_PATH, "--skip-probe"],
                capture_output=True,
                text=True,
                timeout=60,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return "", "刷新脚本执行超时"
        except OSError as exc:
            return "", f"刷新脚本启动失败: {exc}"
        output = "\n".join(
            part.strip()
            for part in (completed.stdout, completed.stderr)
            if part and part.strip()
        )
        if completed.returncode != 0:
            detail = (
                output.splitlines()[-1]
                if output
                else f"刷新脚本退出码 {completed.returncode}"
            )
            return "", detail
        token = self._oauth_console_token(self._cli_login())
        if not token:
            return "", "刷新脚本执行成功但未读取到新的 Console Token"
        return token, ""

    def _post_console(self, token: str, api: str, payload: dict) -> dict:
        response = self.http.post(
            "https://bailian-cs.console.aliyun.com/cli/api.json",
            params={
                "action": "BroadScopeAspnGateway",
                "product": "sfm_bailian",
                "api": api,
            },
            data={
                "params": json.dumps(payload, separators=(",", ":")),
                "region": self.region,
            },
            headers={
                "Accept": "*/*",
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Bearer {token}",
            },
            timeout=self.timeout,
        )
        envelope = response.json()
        inner = envelope.get("data") if isinstance(envelope, dict) else None
        return inner if isinstance(inner, dict) else {}

    def _console(self, api: str, data: dict) -> dict:
        login = self._cli_login()
        switch_agent = os.getenv("BAILIAN_SWITCH_AGENT") or login.get("console_switch_agent")
        cornerstone = {
            "protocol": "V2",
            "console": "ONE_CONSOLE",
            "productCode": "p_efm",
            "switchUserType": 3,
            "consoleSite": "BAILIAN_ALIYUN",
        }
        if switch_agent is not None:
            cornerstone["switchAgent"] = switch_agent

        payload = {
            "Api": api,
            "V": "1.0",
            "Data": {**data, "cornerstoneParam": cornerstone},
        }
        script_attempted = False
        fallback_attempted = False
        refresh_error = ""
        try:
            token = self._resolve_console_token()
        except Exception as exc:
            script_attempted = True
            token, refresh_error = self._refresh_console_token_by_script()
            if not token:
                raise RuntimeError(
                    f"控制台接口 {api} 失败: {exc}，自动刷新失败: "
                    f"{refresh_error or '未知错误'}，请运行 bl auth login --oauth 重新登录"
                ) from exc

        tried: set[str] = set()
        last_error = ""
        while token and token not in tried:
            tried.add(token)
            inner = self._post_console(token, api, payload)
            if inner.get("success", True):
                return inner
            code = inner.get("errorCode")
            if not _is_login_error_code(code):
                message = f"控制台接口 {api} 失败: {code or inner}"
                if refresh_error:
                    message += f"（自动刷新失败: {refresh_error}）"
                raise RuntimeError(message)
            last_error = str(code)
            if not script_attempted:
                script_attempted = True
                refreshed, refresh_error = self._refresh_console_token_by_script()
                if refreshed and refreshed not in tried:
                    token = refreshed
                    continue
                if refreshed and not refresh_error:
                    refresh_error = "刷新脚本返回的 Token 与当前失效 Token 相同"
            if not fallback_attempted:
                fallback_attempted = True
                fallback = ""
                try:
                    fallback = self._exchange_token()
                except Exception as exc:
                    if not refresh_error:
                        refresh_error = str(exc)
                if fallback and fallback not in tried:
                    token = fallback
                    continue
            break
        suffix = (
            f"，自动刷新失败: {refresh_error}"
            if refresh_error
            else "，请运行 bl auth login --oauth 重新登录"
        )
        raise RuntimeError(
            f"控制台接口 {api} 失败: {last_error or '无法获取控制台 token'}{suffix}"
        )

    # ---------- 免费额度 ----------
    def list_free_tier_quotas(self, *, valid_only: bool = True) -> list[QuotaRecord]:
        """返回免费额度列表，字段已归一化为 remaining/total/expires_at。"""
        models = self.list_models(page_size=100, fetch_all=True)
        type_map = {
            item["model"]: resolve_model_type(item.get("capabilities")) for item in models
        }
        model_ids = list(type_map)

        inner = self._console(
            CONSOLE_API, {"queryFreeTierQuotaRequest": {"models": model_ids}}
        )
        node = inner
        for _ in range(3):
            if isinstance(node, dict) and "freeTierQuotas" in node:
                break
            if isinstance(node, dict) and "DataV2" in node:
                node = node["DataV2"]
            elif isinstance(node, dict) and "data" in node:
                node = node["data"]
            else:
                break
        raw = node.get("freeTierQuotas", []) if isinstance(node, dict) else []

        quotas: list[QuotaRecord] = []
        for item in raw:
            name = item.get("model", "")
            total = item.get("quotaInitTotal") or 0
            remaining = item.get("quotaTotal") or 0
            if valid_only and (
                item.get("quotaStatus") != "VALID" or not total
            ):
                continue
            usage = None
            remain_pct = None
            if total:
                usage = round((total - remaining) / total * 100, 1)
                remain_pct = round(remaining / total * 100, 1)
            quotas.append(
                QuotaRecord(
                    model=name,
                    type=type_map.get(name, "-"),
                    remaining=remaining,
                    total=total,
                    expires_at=item.get("quotaValidityPeriod"),
                    status=item.get("quotaStatus", ""),
                    usage_percent=usage,
                    remaining_percent=remain_pct,
                )
            )
        return quotas
