#!/usr/bin/env python3
"""独立刷新百炼 CLI 的 OAuth/Console Token，不依赖也不修改业务代码。

原理：
- 读取 `~/.bailian`（或 BAILIAN_CONFIG_DIR）里的 CLI 登录配置与 OAuth 会话；
- 先探测当前 Console Token 是否仍被控制台网关接受，有效时直接退出，不刷新；
- 只有缺失或被网关判定登录失效时，才用 refreshToken 自动续期并重新生成 Console Token；
- 刷新结果原子写回 `~/.bailian/oauth/<session_ref>.json`，后端业务进程下次请求会直接读到新 token。

常用方式：
    python backend/scripts/refresh_bailian_token.py
    python backend/scripts/refresh_bailian_token.py --force
    python backend/scripts/refresh_bailian_token.py --watch --interval 600

说明：
- `--force` 会忽略当前 token 是否有效，强制用 refreshToken 续期一次；平时不需要。
- `--watch` 常驻运行，每隔 `--interval` 秒探测一次，仅在失效时刷新；也可以交给系统定时任务
  每隔几分钟执行一次不带参数的脚本。
- 如果 refreshToken 本身已失效（例如长期未使用或被撤销），脚本会提示执行
  `bl auth login --oauth`；这一步需要人工在浏览器授权，无法无人值守完成。
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

CONSOLE_API = "zeldaEasy.bailian-commerce.freeTrial.queryFreeTierQuota"
CONSOLE_GATEWAY = "https://bailian-cs.console.aliyun.com"
TOKEN_HOST = "modelstudio.cn-beijing.aliyuncs.com"
TOKEN_PATH = "/modelstudio/cli/generateAccessToken"
TOKEN_ACTION = "GenerateCLIAccessToken"
TOKEN_VERSION = "2026-02-10"
DEFAULT_OAUTH_BASE_URL = "https://oauth.aliyun.com"
REFRESH_MARGIN_MS = 60_000
REQUEST_TIMEOUT = 30
PROBE_MODELS = ["qwen4-max"]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def _config_dir() -> str:
    return os.getenv("BAILIAN_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".bailian")


def _load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise RuntimeError(f"配置文件格式异常: {path}")
    return data


def _atomic_write_json(path: str, data: dict) -> None:
    directory = os.path.dirname(path)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _post(url: str, *, headers: dict[str, str], body: bytes = b"") -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _parse_json_response(status: int, raw: bytes, label: str) -> dict:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError(f"{label}返回非 JSON（HTTP {status}）") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"{label}响应格式异常")
    return payload


def _acs3_headers(
    access_key_id: str,
    access_key_secret: str,
    *,
    host: str,
    path: str,
    action: str,
    version: str,
    body: str = "",
    security_token: str = "",
) -> dict[str, str]:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
    if security_token:
        headers["x-acs-security-token"] = security_token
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
        "ACS3-HMAC-SHA256\n" + hashlib.sha256(canonical_request.encode()).hexdigest()
    )
    signature = hmac.new(
        access_key_secret.encode(), string_to_sign.encode(), hashlib.sha256
    ).hexdigest()
    headers["authorization"] = (
        f"ACS3-HMAC-SHA256 Credential={access_key_id},"
        f"SignedHeaders={';'.join(signed_keys)},Signature={signature}"
    )
    return headers


def _console_cache_key(oauth: dict, login: dict) -> str:
    region = oauth.get("console_region") or login.get("console_region") or "cn-beijing"
    site = oauth.get("console_site") or login.get("console_site") or "domestic"
    gateway = oauth.get("console_gateway") or CONSOLE_GATEWAY
    return json.dumps([region, site, None, gateway], separators=(",", ":"))


def _oauth_context(config_dir: str) -> tuple[dict, dict, str, dict]:
    config_path = os.path.join(config_dir, "config.json")
    if not os.path.isfile(config_path):
        raise RuntimeError(f"未找到百炼 CLI 配置: {config_path}，请先执行 bl auth login --oauth")
    login = _load_json(config_path)
    oauth = login.get("aliyun_oauth")
    if not isinstance(oauth, dict):
        raise RuntimeError("未找到阿里云 OAuth 登录配置，请执行 bl auth login --oauth")
    ref = oauth.get("session_ref")
    if not isinstance(ref, str) or not ref:
        raise RuntimeError("OAuth 配置缺少 session_ref，请执行 bl auth login --oauth")
    session_path = os.path.join(config_dir, "oauth", f"{ref}.json")
    if not os.path.isfile(session_path):
        raise RuntimeError(f"未找到 OAuth 会话文件: {session_path}，请执行 bl auth login --oauth")
    doc = _load_json(session_path)
    session = doc.get("session")
    if not isinstance(session, dict):
        raise RuntimeError("OAuth 会话文件格式异常，请执行 bl auth login --oauth")
    return login, oauth, session_path, doc


def _cached_console_token(login: dict, oauth: dict, session: dict) -> str:
    tokens = session.get("consoleTokens")
    if not isinstance(tokens, dict):
        return ""
    key = _console_cache_key(oauth, login)
    entry = tokens.get(key)
    if isinstance(entry, dict) and isinstance(entry.get("token"), str):
        return entry["token"]
    region = oauth.get("console_region") or login.get("console_region") or "cn-beijing"
    site = oauth.get("console_site") or login.get("console_site") or "domestic"
    for raw_key, value in tokens.items():
        if not isinstance(value, dict) or not isinstance(value.get("token"), str):
            continue
        try:
            entry = json.loads(raw_key)
        except (TypeError, ValueError):
            continue
        if len(entry) >= 2 and entry[0] == region and entry[1] == site:
            return value["token"]
    return ""


def _probe_console_token(login: dict, oauth: dict, token: str) -> tuple[str, str]:
    """返回 (state, detail)，state 为 valid / invalid_auth / error。"""
    if not token:
        return "invalid_auth", "未缓存 Console Token"
    region = oauth.get("console_region") or login.get("console_region") or "cn-beijing"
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
        "Api": CONSOLE_API,
        "V": "1.0",
        "Data": {
            "queryFreeTierQuotaRequest": {"models": PROBE_MODELS},
            "cornerstoneParam": cornerstone,
        },
    }
    gateway = str(oauth.get("console_gateway") or CONSOLE_GATEWAY).rstrip("/")
    query = urllib.parse.urlencode(
        {
            "action": "BroadScopeAspnGateway",
            "product": "sfm_bailian",
            "api": CONSOLE_API,
        }
    )
    body = urllib.parse.urlencode(
        {
            "params": json.dumps(payload, separators=(",", ":")),
            "region": region,
        }
    ).encode("utf-8")
    try:
        status, raw = _post(
            f"{gateway}/cli/api.json?{query}",
            headers={
                "Accept": "*/*",
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Bearer {token}",
            },
            body=body,
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return "error", f"网络请求失败: {exc}"
    try:
        envelope = _parse_json_response(status, raw, "控制台接口")
    except RuntimeError as exc:
        return "error", str(exc)
    inner = envelope.get("data")
    if not isinstance(inner, dict):
        return "error", f"控制台接口响应异常（HTTP {status}）"
    if inner.get("success", True):
        return "valid", "Console Token 有效"
    code = str(inner.get("errorCode") or inner.get("errorMsg") or "未知错误")
    if "notlog" in code.lower():
        return "invalid_auth", f"网关返回登录失效: {code}"
    return "error", f"控制台接口失败: {code}"


def _post_oauth_json(
    url: str, *, headers: dict[str, str], body: bytes
) -> dict:
    try:
        status, raw = _post(url, headers=headers, body=body)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"OAuth 请求失败: {exc}") from exc
    payload = _parse_json_response(status, raw, "OAuth ")
    if status >= 400 or payload.get("error") or payload.get("Success") is False:
        detail = (
            payload.get("error_description")
            or payload.get("Message")
            or payload.get("message")
            or payload.get("error")
            or f"HTTP {status}"
        )
        raise RuntimeError(f"OAuth 失败: {str(detail)[:200]}")
    return payload


def _refresh_access_token(oauth: dict, session: dict, session_path: str, doc: dict) -> str:
    base_url = str(oauth.get("oauth_base_url") or DEFAULT_OAUTH_BASE_URL).rstrip("/")
    client_id = str(oauth.get("client_id") or "")
    refresh_token = str(session.get("refreshToken") or "")
    if not client_id or not refresh_token:
        raise RuntimeError("OAuth 会话缺少 refreshToken，请执行 bl auth login --oauth 重新登录")
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": refresh_token,
        }
    ).encode("utf-8")
    try:
        payload = _post_oauth_json(
            f"{base_url}/v1/token",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            body=body,
        )
    except RuntimeError as exc:
        raise RuntimeError(
            f"{exc}；如 refreshToken 已失效请执行 bl auth login --oauth 重新登录"
        ) from exc
    access_token = payload.get("access_token")
    try:
        expires_seconds = float(payload.get("expires_in"))
    except (TypeError, ValueError):
        expires_seconds = 0.0
    if not isinstance(access_token, str) or not access_token.strip() or expires_seconds <= 0:
        raise RuntimeError("OAuth 刷新响应缺少 access_token 或 expires_in，请重新登录")
    new_refresh = payload.get("refresh_token")
    if isinstance(new_refresh, str) and new_refresh.strip():
        session["refreshToken"] = new_refresh.strip()
    session["accessToken"] = access_token.strip()
    session["accessTokenExpiresAt"] = int(time.time() * 1000 + expires_seconds * 1000)
    session.pop("sts", None)
    session["refreshPending"] = False
    doc["session"] = session
    # 刷新令牌可能轮换，拿到响应后立刻落盘，避免后续步骤失败丢失新 refreshToken。
    _atomic_write_json(session_path, doc)
    return session["accessToken"]


def _exchange_sts(oauth: dict, access_token: str) -> dict:
    base_url = str(oauth.get("oauth_base_url") or DEFAULT_OAUTH_BASE_URL).rstrip("/")
    payload = _post_oauth_json(
        f"{base_url}/v1/exchange",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        body=b"",
    )
    key_id = payload.get("AccessKeyId") or payload.get("accessKeyId")
    key_secret = payload.get("AccessKeySecret") or payload.get("accessKeySecret")
    security_token = payload.get("SecurityToken") or payload.get("securityToken")
    expiration = payload.get("Expiration") or payload.get("expiration")
    expires_at = 0
    if isinstance(expiration, (int, float)):
        expires_at = int(expiration)
    elif isinstance(expiration, str):
        try:
            parsed = datetime.fromisoformat(expiration.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            expires_at = int(parsed.timestamp() * 1000)
        except ValueError:
            expires_at = 0
    if (
        not isinstance(key_id, str)
        or not key_id.strip()
        or not isinstance(key_secret, str)
        or not key_secret.strip()
        or not isinstance(security_token, str)
        or not security_token.strip()
        or expires_at <= _now_ms()
    ):
        raise RuntimeError("OAuth 置换未返回有效 STS 凭据，请重新登录")
    return {
        "accessKeyId": key_id.strip(),
        "accessKeySecret": key_secret.strip(),
        "securityToken": security_token.strip(),
        "expiresAt": expires_at,
    }


def _generate_console_token(oauth: dict, sts: dict) -> str:
    host = str(oauth.get("modelstudio_host") or TOKEN_HOST)
    headers = _acs3_headers(
        str(sts["accessKeyId"]),
        str(sts["accessKeySecret"]),
        host=host,
        path=TOKEN_PATH,
        action=TOKEN_ACTION,
        version=TOKEN_VERSION,
        security_token=str(sts["securityToken"]),
    )
    try:
        status, raw = _post(f"https://{host}{TOKEN_PATH}", headers=headers)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"换取控制台 token 请求失败: {exc}") from exc
    payload = _parse_json_response(status, raw, "换取控制台 token ")
    token = payload.get("cliAccessToken")
    if not isinstance(token, str) or not token.strip():
        denied = payload.get("AccessDeniedDetail")
        detail = denied.get("AuthAction") if isinstance(denied, dict) else None
        raise RuntimeError(f"换取控制台 token 失败: {detail or payload}")
    return token.strip()


def refresh_console_token(
    *, force_oauth: bool = False, skip_probe: bool = False
) -> tuple[str, bool]:
    """确保并返回可用的 Console Token。返回 (token, 是否发生了续期)。"""
    config_dir = _config_dir()
    login, oauth, session_path, doc = _oauth_context(config_dir)
    session = doc["session"]
    key = _console_cache_key(oauth, login)
    tokens = session.get("consoleTokens")
    if not isinstance(tokens, dict):
        tokens = {}
    cached = _cached_console_token(login, oauth, session)

    if not force_oauth and not skip_probe:
        state, detail = _probe_console_token(login, oauth, cached)
        if state == "valid":
            return cached, False
        if state == "error":
            raise RuntimeError(detail)

    now_ms = _now_ms()
    sts = session.get("sts") if isinstance(session.get("sts"), dict) else {}
    sts_valid = (
        isinstance(sts, dict)
        and all(
            isinstance(sts.get(field), str) and sts.get(field)
            for field in ("accessKeyId", "accessKeySecret", "securityToken")
        )
        and isinstance(sts.get("expiresAt"), (int, float))
        and sts["expiresAt"] > now_ms + REFRESH_MARGIN_MS
    )
    if force_oauth or not sts_valid:
        access_refreshed = False
        access_token = session.get("accessToken")
        expires_at = session.get("accessTokenExpiresAt")
        needs_refresh = (
            force_oauth
            or not isinstance(access_token, str)
            or not access_token.strip()
            or not isinstance(expires_at, (int, float))
            or expires_at <= now_ms + REFRESH_MARGIN_MS
        )
        if needs_refresh:
            access_token = _refresh_access_token(oauth, session, session_path, doc)
            access_refreshed = True
        try:
            sts = _exchange_sts(oauth, str(access_token))
        except Exception:
            if needs_refresh:
                raise
            access_token = _refresh_access_token(oauth, session, session_path, doc)
            sts = _exchange_sts(oauth, access_token)
            access_refreshed = True
        session["sts"] = sts
        session["refreshPending"] = False
        doc["session"] = session
        _atomic_write_json(session_path, doc)
    else:
        access_refreshed = False

    token = _generate_console_token(oauth, sts)
    tokens[key] = {"token": token}
    session["consoleTokens"] = tokens
    session["refreshPending"] = False
    doc["session"] = session
    _atomic_write_json(session_path, doc)

    if not force_oauth and not skip_probe:
        state, detail = _probe_console_token(login, oauth, token)
        if state == "invalid_auth":
            if access_refreshed:
                raise RuntimeError(f"已自动续期但 Console Token 仍被拒绝: {detail}")
            # 旧 STS 签出的 token 仍不被接受，再强制续期一次 OAuth 会话。
            return refresh_console_token(force_oauth=True)
        if state == "error":
            _log(f"续期成功，但校验请求异常（已保留新 token）: {detail}")
    return token, True


def _run_once(*, force: bool, verbose: bool, skip_probe: bool = False) -> int:
    try:
        token, refreshed = refresh_console_token(
            force_oauth=force, skip_probe=skip_probe
        )
    except Exception as exc:
        _log(f"刷新失败: {exc}")
        return 1
    if refreshed:
        _log(f"已刷新 OAuth/Console Token（{token[:4]}…{token[-4:]}）")
    elif verbose:
        _log("Console Token 有效，无需刷新")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="独立检查并刷新百炼 CLI 的 OAuth/Console Token（不依赖业务代码）"
    )
    parser.add_argument("--force", action="store_true", help="忽略当前 token，强制续期一次")
    parser.add_argument(
        "--skip-probe",
        action="store_true",
        help="跳过网关探活直接按需刷新（接口层收到登录失效后自动调用时使用）",
    )
    parser.add_argument("--watch", action="store_true", help="常驻运行，定时探测并仅在失效时刷新")
    parser.add_argument(
        "--interval",
        type=int,
        default=600,
        help="--watch 的探测间隔秒数（默认 600；有效 token 不会触发刷新）",
    )
    parser.add_argument("--verbose", action="store_true", help="有效时也输出日志")
    args = parser.parse_args(argv)
    if args.interval < 30:
        parser.error("--interval 不能小于 30 秒")
    if args.watch and args.skip_probe:
        parser.error("--skip-probe 不能与 --watch 同时使用")
    if not args.watch:
        return _run_once(
            force=args.force, verbose=args.verbose, skip_probe=args.skip_probe
        )

    _log(f"开始监控百炼 Console Token，每 {args.interval}s 检查一次（Ctrl+C 退出）")
    try:
        while True:
            _run_once(force=False, verbose=args.verbose)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        _log("已停止监控")
        return 0


if __name__ == "__main__":
    sys.exit(main())
