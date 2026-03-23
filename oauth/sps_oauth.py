"""
Shared OAuth 2.0 logic: refresh, client_credentials, authorization code (local callback).

OAUTH_AUTO_AUTHORIZE (default on): if no / invalid refresh — local callback + login.
Disable interactive entirely: OAUTH_AUTO_AUTHORIZE=0 (need valid OAUTH_REFRESH_TOKEN or OAUTH_ACCESS_TOKEN).

OAUTH_OPEN_BROWSER: default 1 — open login URL automatically; 0 — print URL only.

OAUTH_BROWSER_BACKGROUND: default 0 — normal login window (form visible). 1 — background/minimize
(on Windows the form may hide in the taskbar so it looks like “nothing happens”).

Callback page tries to close the tab / navigate to about:blank (browser limits may leave the tab).

After printing URL the script waits for GET on redirect_uri. OAUTH_CALLBACK_TIMEOUT — seconds (default 600).
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from dotenv import load_dotenv

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))


def _ensure_stdio_utf8() -> None:
    """Windows / VS Code Code Runner: Cyrillic in console instead of \\uXXXX escapes."""
    if sys.platform != "win32":
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


_ensure_stdio_utf8()

DEFAULT_AUTHORIZE_URL = "https://auth.test.spsapps.net/authorize"
DEFAULT_TOKEN_URL = "https://auth.test.spsapps.net/oauth/token"
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/callback"

# After successful redirect — try to close tab (window.close not always honored).
_OAUTH_CALLBACK_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>OAuth</title></head><body>
<script>
(function () {
  try { window.close(); } catch (e) {}
  setTimeout(function () {
    try { location.replace("about:blank"); } catch (e) {}
  }, 50);
  setTimeout(function () {
    try { window.close(); } catch (e) {}
  }, 400);
})();
</script>
<p>Authorization complete. The tab will close or clear automatically; otherwise close it manually.</p>
</body></html>
"""


def decode_jwt_payload_unsafe(token: str) -> Optional[Dict[str, Any]]:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        raw = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        return json.loads(raw.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _truthy_auto_authorize() -> bool:
    v = (os.environ.get("OAUTH_AUTO_AUTHORIZE") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _truthy_open_browser() -> bool:
    v = (os.environ.get("OAUTH_OPEN_BROWSER") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _truthy_browser_background() -> bool:
    v = (os.environ.get("OAUTH_BROWSER_BACKGROUND") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _open_auth_url(url: str) -> None:
    """Open login URL; in background mode — without activating window (OS-dependent)."""
    if not _truthy_browser_background():
        webbrowser.open(url)
        return
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    try:
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                ["cmd", "/c", "start", "/min", "", url],
                creationflags=flags,
                **kwargs,
            )
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-g", url], **kwargs)
            return
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", url], start_new_session=True, **kwargs)
            return
    except OSError:
        pass
    webbrowser.open(url)


def _bind_address_for_loopback_callback(parsed_host: str) -> str:
    """0.0.0.0 accepts both 127.0.0.1 and localhost (avoids browser hitting different loopback)."""
    if parsed_host in ("127.0.0.1", "localhost"):
        return "0.0.0.0"
    return parsed_host


def _check_tcp_port_free(bind_host: str, port: int) -> None:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind((bind_host, port))
    except OSError as e:
        raise RuntimeError(
            f"Port {port} in use or unavailable ({bind_host}): {e}. "
            f"Close the other process on this port or change OAUTH_REDIRECT_URI (different port)."
        ) from e
    finally:
        probe.close()


def _normalize_token_url(url: str) -> str:
    u = url.strip().rstrip("/")
    if not u.endswith("/oauth/token"):
        u = u + "/oauth/token"
    return u


def _parse_redirect(redirect_uri: str) -> Tuple[str, int, str]:
    raw = redirect_uri.strip()
    if raw.startswith("hhttp://"):
        raw = "http://" + raw[len("hhttp://") :]
    u = urlparse(raw)
    if u.scheme not in ("http", "https"):
        raise ValueError(
            "OAUTH_REDIRECT_URI must start with http:// or https:// "
            f"(scheme={u.scheme!r}, value={raw!r})"
        )
    host = u.hostname or "127.0.0.1"
    port = u.port
    if port is None:
        port = 443 if u.scheme == "https" else 80
    path = u.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    return host, port, path


def _authorize_url(
    authorize_base: str,
    client_id: str,
    redirect_uri: str,
    scope: str,
    audience: str,
    state: str,
) -> str:
    base = authorize_base.rstrip("/")
    if not base.endswith("/authorize"):
        base = base + "/authorize"
    q: Dict[str, str] = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
    }
    if scope:
        q["scope"] = scope
    if audience:
        q["audience"] = audience
    return base + "?" + urlencode(q)


def exchange_authorization_code(
    token_url: str,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
) -> Dict[str, Any]:
    r = requests.post(
        token_url,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=60,
    )
    if not r.ok:
        sys.stderr.write(f"Token exchange error {r.status_code}: {r.text}\n")
        r.raise_for_status()
    return r.json()


def run_authorization_code_flow() -> Dict[str, Any]:
    """Local HTTP callback + exchange code for tokens. Returns full token endpoint response."""
    client_id = os.environ["OAUTH_CLIENT_ID"].strip()
    client_secret = os.environ["OAUTH_CLIENT_SECRET"].strip()
    redirect_uri = (os.environ.get("OAUTH_REDIRECT_URI") or DEFAULT_REDIRECT_URI).strip()
    authorize_base = (os.environ.get("OAUTH_AUTHORIZE_URL") or DEFAULT_AUTHORIZE_URL).strip()
    token_url = _normalize_token_url(
        (os.environ.get("OAUTH_TOKEN_URL") or DEFAULT_TOKEN_URL).strip()
    )
    scope = os.environ.get("OAUTH_SCOPE", "openid profile email offline_access").strip()
    audience = os.environ.get("OAUTH_AUDIENCE", "").strip()

    host, port, callback_path = _parse_redirect(redirect_uri)
    bind_host = _bind_address_for_loopback_callback(host)
    if host not in ("127.0.0.1", "localhost"):
        sys.stderr.write(
            "Warning: callback is not on localhost — server must be reachable from the internet.\n"
        )

    _check_tcp_port_free(bind_host, port)

    state = secrets.token_urlsafe(24)
    result: Dict[str, Optional[str]] = {"code": None, "error": None, "state_ok": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path != callback_path:
                self.send_error(404, "Not Found")
                return
            qs = parse_qs(u.query)
            if qs.get("error"):
                result["error"] = qs.get("error", [""])[0] + ": " + qs.get(
                    "error_description", [""]
                )[0]
            elif qs.get("code"):
                got_state = qs.get("state", [""])[0]
                result["state_ok"] = "1" if got_state == state else "0"
                if got_state != state:
                    result["error"] = "state mismatch (possible CSRF)"
                else:
                    result["code"] = qs.get("code", [""])[0]
            body = _OAUTH_CALLBACK_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    auth_url = _authorize_url(
        authorize_base, client_id, redirect_uri, scope, audience, state
    )
    if _truthy_open_browser():
        sys.stderr.write(
            "OAuth: opening login in browser"
            + (" (background / minimized)" if _truthy_browser_background() else "")
            + ". URL:\n"
            + auth_url
            + "\n"
        )
    else:
        sys.stderr.write(
            "OAuth: open in browser manually (OAUTH_OPEN_BROWSER=0). URL:\n" + auth_url + "\n"
        )
    timeout_sec = float((os.environ.get("OAUTH_CALLBACK_TIMEOUT") or "600").strip())
    deadline = time.monotonic() + timeout_sec
    server = HTTPServer((bind_host, port), CallbackHandler)
    server.socket.settimeout(1.0)
    try:
        if _truthy_open_browser():
            _open_auth_url(auth_url)
        sys.stderr.write(
            "OAuth: next steps:\n"
            "  1) If OAUTH_BROWSER_BACKGROUND=1 — restore the browser window from the taskbar.\n"
            "  2) On auth.test.spsapps.net sign in (SSO/form) and allow access.\n"
            "  3) On success the address should become "
            + redirect_uri
            + " (or IdP error in the same tab).\n"
            "  4) If you see redirect_uri mismatch — add the exact Allowed Callback URL in Auth0 as in .env.\n"
        )
        sys.stderr.write(
            "OAuth: waiting for GET on "
            + redirect_uri
            + f"\n  (listening *:{port}, timeout {int(timeout_sec)} s; do not block Python on this port in firewall).\n"
        )
        while time.monotonic() < deadline:
            if result["code"] or result["error"]:
                break
            try:
                server.handle_request()
            except socket.timeout:
                continue
    finally:
        server.server_close()

    if not result["code"] and not result["error"]:
        raise RuntimeError(
            "OAuth: callback wait timeout — no GET on "
            + redirect_uri
            + ". Open the authorization URL from the console, finish login; check port "
            + str(port)
            + " and firewall. Increase OAUTH_CALLBACK_TIMEOUT if needed."
        )

    if result["error"]:
        raise RuntimeError("OAuth: " + str(result["error"]))
    if result.get("state_ok") != "1" or not result["code"]:
        raise RuntimeError("OAuth: no authorization code received.")

    return exchange_authorization_code(
        token_url, client_id, client_secret, str(result["code"]), redirect_uri
    )


def _load_token_file(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _save_refresh_to_token_file(path: str, refresh_token: str) -> None:
    data: Dict[str, Any] = {}
    existing = _load_token_file(path)
    if isinstance(existing, dict):
        data.update(existing)
    data["refresh_token"] = refresh_token
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    sys.stderr.write(f"OAuth: refresh_token saved to {path}\n")


def _resolve_refresh_token() -> str:
    r = os.environ.get("OAUTH_REFRESH_TOKEN", "").strip()
    if r:
        return r
    path = os.environ.get("OAUTH_TOKEN_PATH", "").strip()
    if not path:
        return ""
    data = _load_token_file(path)
    if not data:
        return ""
    t = data.get("refresh_token")
    return str(t).strip() if t else ""


def get_access_token() -> str:
    static = os.environ.get("OAUTH_ACCESS_TOKEN", "").strip()
    if static:
        return static

    token_url = _normalize_token_url(
        (os.environ.get("OAUTH_TOKEN_URL") or DEFAULT_TOKEN_URL).strip()
    )
    client_id = os.environ["OAUTH_CLIENT_ID"].strip()
    client_secret = os.environ["OAUTH_CLIENT_SECRET"].strip()
    audience = os.environ.get("OAUTH_AUDIENCE", "").strip()
    m2m_scope = os.environ.get("OAUTH_M2M_SCOPE", "").strip()
    token_path = os.environ.get("OAUTH_TOKEN_PATH", "").strip()

    refresh = _resolve_refresh_token()

    def _post_token(data: Dict[str, str]) -> requests.Response:
        return requests.post(
            token_url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=60,
        )

    def _emit_debug(tok: str) -> None:
        if os.environ.get("OAUTH_DEBUG", "").strip().lower() in ("1", "true", "yes"):
            claims = decode_jwt_payload_unsafe(tok)
            sys.stderr.write(
                f"[OAUTH_DEBUG] JWT claims (unsafe decode): {json.dumps(claims, indent=2)}\n"
            )

    def _from_payload(payload: Dict[str, Any]) -> str:
        token = payload.get("access_token")
        if not token:
            raise RuntimeError(f"No access_token in token response: {payload!r}")
        tok = str(token)
        new_refresh = payload.get("refresh_token")
        if new_refresh and token_path:
            _save_refresh_to_token_file(token_path, str(new_refresh))
        _emit_debug(tok)
        return tok

    if refresh:
        data_rt: Dict[str, str] = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh,
        }
        resp = _post_token(data_rt)
        if resp.ok:
            return _from_payload(resp.json())
        sys.stderr.write(f"Token endpoint (refresh) error {resp.status_code}: {resp.text}\n")
        if _truthy_auto_authorize():
            sys.stderr.write("OAuth: retrying interactive login…\n")
            tokens = run_authorization_code_flow()
            new_r = tokens.get("refresh_token")
            if new_r and token_path:
                _save_refresh_to_token_file(token_path, str(new_r))
            elif new_r:
                sys.stderr.write(
                    "Add OAUTH_REFRESH_TOKEN=... or OAUTH_TOKEN_PATH to .env for auto-save.\n"
                )
            return _from_payload(tokens)
        resp.raise_for_status()

    if _truthy_auto_authorize():
        sys.stderr.write("OAuth: no refresh_token — interactive login…\n")
        tokens = run_authorization_code_flow()
        new_r = tokens.get("refresh_token")
        if new_r and token_path:
            _save_refresh_to_token_file(token_path, str(new_r))
        elif new_r:
            sys.stderr.write(
                "Add OAUTH_REFRESH_TOKEN=... or OAUTH_TOKEN_PATH=.oauth_tokens.json to .env\n"
            )
        return _from_payload(tokens)

    data_cc: Dict[str, str] = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if audience:
        data_cc["audience"] = audience
    if m2m_scope:
        data_cc["scope"] = m2m_scope
    resp = _post_token(data_cc)
    if not resp.ok:
        sys.stderr.write(f"Token endpoint error {resp.status_code}: {resp.text}\n")
        resp.raise_for_status()
    return _from_payload(resp.json())
