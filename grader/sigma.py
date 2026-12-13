"""Sigma 학원관리(edu.ptec.kr) 연결 — 로컬 Claude 로 조회·관리.

sigma-academy 플러그인(09_mcp/sigma-academy/scripts/sigma.mjs)과 같은 방식·같은 토큰 파일을 쓴다.
  - OAuth: 동적 등록 + PKCE, 127.0.0.1 루프백 콜백 (서버 변경 없음, 학원 설정 > Claude 연결에서 해제 가능)
  - 토큰: ~/.sigma-academy/credentials.json  (플러그인과 공유 — 한쪽에서 연결하면 다른 쪽도 연결됨)
  - 갱신 잠금: ~/.sigma-academy/refresh.lock (여러 프로세스가 동시에 리프레시 토큰을 쓰지 않도록)
화면은 /api/sigma/* 로 도구를 직접 부르고, Claude 대화 패널은 /api/sigma/mcp 를 MCP(HTTP) 서버로 쓴다.
권한은 로그인한 직원의 학원·권한 범위 그대로이며, 수정은 prepare_change → (선생님 확인) → apply_change 두 단계다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

log = logging.getLogger(__name__)

DIR = Path.home() / ".sigma-academy"
CRED = DIR / "credentials.json"
LOCK = DIR / "refresh.lock"
DEFAULT_URL = "https://edu.ptec.kr"
UA = "study-grader-sigma/1.0"
NOT_LOGGED_IN = "Sigma 에 연결되어 있지 않습니다. 학원관리 화면에서 '🔑 로그인'을 눌러 로그인·승인하세요."

# 화면의 '빠른 조회' 버튼 (서버에 있는 도구만 보인다)
QUICK = [
    ("academy_overview", "학원 현황"), ("monthly_trend", "월별 추이"), ("class_stats", "반별 통계"),
    ("attendance_alerts", "출결 알림"), ("learning_alerts", "학습 알림"), ("unpaid_invoices", "미납"),
]


class SigmaError(Exception):
    pass


# ------------------------------------------------------------------ 토큰 파일
def load() -> dict | None:
    try:
        return json.loads(CRED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(c: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = CRED.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CRED)


def origin(url: str) -> str:
    """설정의 SIGMA 주소(예: https://edu.ptec.kr/app/#/login) → https://edu.ptec.kr"""
    u = urllib.parse.urlsplit((url or "").strip() or DEFAULT_URL)
    return f"{u.scheme or 'https'}://{u.netloc or u.path}".rstrip("/")


def base_url(c: dict | None, fallback: str = DEFAULT_URL) -> str:
    return ((c or {}).get("url") or fallback).rstrip("/")


# ------------------------------------------------------------------ HTTP
def _req(url: str, data: bytes | None = None, headers: dict | None = None, method: str | None = None,
         timeout: int = 60) -> tuple[int, dict, bytes]:
    h = {"User-Agent": UA, **(headers or {})}
    r = urllib.request.Request(url, data=data, headers=h, method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(r, timeout=timeout) as res:
            return res.status, {k.lower(): v for k, v in res.headers.items()}, res.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read() or b""
    except urllib.error.URLError as e:
        raise SigmaError(f"Sigma 서버에 연결할 수 없습니다: {e.reason}") from e


def _form(url: str, params: dict) -> dict:
    st, _, body = _req(url, urllib.parse.urlencode(params).encode(),
                       {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        b = json.loads(body or b"{}")
    except ValueError:
        b = {}
    if st >= 400:
        e = SigmaError(b.get("error_description") or b.get("error") or f"HTTP {st}")
        e.oauth = b.get("error")  # type: ignore[attr-defined]
        raise e
    return b


def _metadata(url: str) -> dict:
    st, _, body = _req(f"{url}/.well-known/oauth-authorization-server", headers={"Accept": "application/json"})
    if st != 200:
        raise SigmaError(f"인가 서버 정보를 가져올 수 없습니다 (HTTP {st})")
    return json.loads(body)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


# ------------------------------------------------------------------ 로그인 (백그라운드 — 화면이 상태를 물어 본다)
class Login:
    def __init__(self):
        self.state = "idle"      # idle | waiting | ok | error
        self.message = ""
        self.auth_url = ""
        self.thread: threading.Thread | None = None
        self.httpd: HTTPServer | None = None

    def public(self) -> dict:
        return {"state": self.state, "message": self.message, "auth_url": self.auth_url}


LOGIN = Login()


def start_login(url: str, open_browser=None) -> dict:
    if LOGIN.state == "waiting" and LOGIN.thread and LOGIN.thread.is_alive():
        return LOGIN.public()
    LOGIN.state, LOGIN.message, LOGIN.auth_url = "waiting", "브라우저에서 Sigma 에 로그인하고 '연결 허용'을 누르세요.", ""
    ready = threading.Event()
    LOGIN.thread = threading.Thread(target=_login, args=(url.rstrip("/"), open_browser, ready), daemon=True)
    LOGIN.thread.start()
    ready.wait(20)
    return LOGIN.public()


def cancel_login() -> None:
    if LOGIN.httpd:
        threading.Thread(target=LOGIN.httpd.shutdown, daemon=True).start()
    if LOGIN.state == "waiting":
        LOGIN.state, LOGIN.message = "error", "연결을 취소했습니다."


def _login(url: str, open_browser, ready: threading.Event) -> None:
    got: dict = {}

    class CB(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            p = urllib.parse.urlsplit(self.path)
            if p.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            q = dict(urllib.parse.parse_qsl(p.query))
            ok = bool(q.get("code")) and q.get("state") == got.get("state")
            msg = "이 창을 닫고 학습관리로 돌아가세요." if ok else (q.get("error_description") or q.get("error") or "잘못된 응답")
            body = (f'<meta charset="utf-8"><body style="font-family:sans-serif;padding:3em">'
                    f'<h2>{"Sigma 연결 완료" if ok else "Sigma 연결 실패"}</h2><p>{msg}</p></body>').encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            got["q"] = q
            got["ok"] = ok
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    httpd = None
    try:
        meta = _metadata(url)
        httpd = HTTPServer(("127.0.0.1", 0), CB)
        LOGIN.httpd = httpd
        redirect = f"http://127.0.0.1:{httpd.server_address[1]}/callback"
        st, _, body = _req(meta["registration_endpoint"], json.dumps({
            "client_name": "Claude (로컬 PC · 학습관리)", "redirect_uris": [redirect], "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}).encode(),
            {"Content-Type": "application/json", "Accept": "application/json"})
        reg = json.loads(body or b"{}")
        if st >= 400:
            raise SigmaError(reg.get("error_description") or reg.get("error") or f"등록 실패 HTTP {st}")
        verifier = _b64(secrets.token_bytes(48))
        challenge = _b64(hashlib.sha256(verifier.encode()).digest())
        got["state"] = _b64(secrets.token_bytes(16))
        LOGIN.auth_url = meta["authorization_endpoint"] + "?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": reg["client_id"], "redirect_uri": redirect,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": got["state"],
            "scope": " ".join(meta.get("scopes_supported") or []), "resource": f"{url}/mcp"})
        ready.set()
        if open_browser:              # 콜백 서버가 도는 동안 열리도록 따로
            def _open(u=LOGIN.auth_url):
                try:
                    open_browser(u)
                except Exception:  # noqa: BLE001 — 주소를 직접 열면 된다
                    pass
            threading.Thread(target=_open, daemon=True).start()
        timer = threading.Timer(300, httpd.shutdown)
        timer.daemon = True
        timer.start()
        httpd.serve_forever()
        timer.cancel()
        if LOGIN.state != "waiting":          # 취소됨
            return
        q = got.get("q")
        if not q:
            raise SigmaError("5분 안에 승인이 끝나지 않았습니다. 다시 시도하세요.")
        if not got.get("ok"):
            raise SigmaError("연결을 거부했습니다." if q.get("error") == "access_denied"
                             else f"승인 실패: {q.get('error') or 'state 불일치'}")
        tok = _form(meta["token_endpoint"], {"grant_type": "authorization_code", "code": q["code"],
                                             "code_verifier": verifier, "client_id": reg["client_id"],
                                             "redirect_uri": redirect})
        save({"url": url, "clientId": reg["client_id"], "tokenEndpoint": meta["token_endpoint"],
              "revocationEndpoint": meta.get("revocation_endpoint") or f"{url}/oauth/revoke",
              "accessToken": tok["access_token"], "refreshToken": tok.get("refresh_token"),
              "expiresAt": int((time.time() + (tok.get("expires_in") or 3600)) * 1000),
              "connectedAt": time.strftime("%Y-%m-%dT%H:%M:%S")})
        _tools_cache.clear()
        LOGIN.state, LOGIN.message = "ok", f"연결되었습니다: {url}"
    except Exception as e:  # noqa: BLE001
        log.warning("Sigma 로그인 실패: %s", e)
        LOGIN.state, LOGIN.message = "error", str(e)
    finally:
        ready.set()
        LOGIN.httpd = None
        if httpd:
            httpd.server_close()


def logout() -> None:
    c = load()
    if c and c.get("refreshToken"):
        try:
            _form(c.get("revocationEndpoint") or f"{base_url(c)}/oauth/revoke",
                  {"token": c["refreshToken"], "client_id": c.get("clientId", "")})
        except Exception:  # noqa: BLE001 — 이미 해제됨
            pass
    try:
        CRED.unlink()
    except OSError:
        pass
    _tools_cache.clear()


# ------------------------------------------------------------------ 토큰 갱신 (잠금 — sigma.mjs 와 같은 파일)
def _with_lock(fn):
    DIR.mkdir(parents=True, exist_ok=True)
    for i in range(200):
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - LOCK.stat().st_mtime > 30:
                    LOCK.unlink()
            except OSError:
                pass
            time.sleep(0.15)
            continue
        try:
            return fn()
        finally:
            os.close(fd)
            try:
                LOCK.unlink()
            except OSError:
                pass
    raise SigmaError("토큰 갱신 잠금을 얻지 못했습니다.")


def access_token(force: bool = False, seen: str | None = None) -> dict:
    c = load()
    if not c or not c.get("refreshToken"):
        raise SigmaError(NOT_LOGGED_IN)
    if not force and c.get("accessToken") and c.get("expiresAt", 0) - time.time() * 1000 > 60_000:
        return c

    def refresh():
        c2 = load()                         # 다른 프로세스가 먼저 갱신했을 수 있다
        if not c2 or not c2.get("refreshToken"):
            raise SigmaError(NOT_LOGGED_IN)
        if c2.get("accessToken") and c2["accessToken"] != seen and c2.get("expiresAt", 0) - time.time() * 1000 > 60_000:
            return c2
        try:
            tok = _form(c2["tokenEndpoint"], {"grant_type": "refresh_token", "refresh_token": c2["refreshToken"],
                                              "client_id": c2["clientId"]})
        except SigmaError as e:
            if getattr(e, "oauth", None) == "invalid_grant":
                save({**c2, "accessToken": None, "refreshToken": None})
                raise SigmaError("Sigma 연결이 해제되었거나 만료되었습니다. 다시 연결하세요.") from e
            raise
        c2 = {**c2, "accessToken": tok["access_token"], "refreshToken": tok.get("refresh_token") or c2["refreshToken"],
              "expiresAt": int((time.time() + (tok.get("expires_in") or 3600)) * 1000)}
        save(c2)
        return c2
    return _with_lock(refresh)


# ------------------------------------------------------------------ MCP (JSON-RPC over HTTP)
def forward(body: bytes, session: str | None = None) -> tuple[int, dict, bytes]:
    """JSON-RPC 본문을 Sigma /mcp 로 그대로 보낸다(토큰은 여기서 붙이고, 401 이면 한 번 갱신 후 재시도)."""
    c = access_token()
    for attempt in range(2):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "Authorization": f"Bearer {c['accessToken']}"}
        if session:
            h["Mcp-Session-Id"] = session
        st, hd, out = _req(f"{base_url(c)}/mcp", body, h, timeout=120)
        if st == 401 and attempt == 0:
            c = access_token(True, c["accessToken"])
            continue
        if st == 401:
            raise SigmaError("인증에 실패했습니다. 다시 연결하세요.")
        return st, hd, out
    raise SigmaError("인증에 실패했습니다.")


_rpc_id = 0
_rpc_lock = threading.Lock()


def rpc(method: str, params: dict | None = None) -> dict:
    global _rpc_id
    with _rpc_lock:
        _rpc_id += 1
        rid = _rpc_id
    st, hd, out = forward(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}).encode())
    text = out.decode("utf-8", "replace")
    if "text/event-stream" in hd.get("content-type", ""):
        datas = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:") and ln[5:].strip()]
        msgs = [json.loads(d) for d in datas]
        body = next((m for m in msgs if m.get("id") == rid), msgs[-1] if msgs else {})
    else:
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            raise SigmaError(f"Sigma 응답(HTTP {st})을 해석할 수 없습니다: {text[:300]}")
    if st >= 400 and not body.get("jsonrpc"):
        raise SigmaError(f"HTTP {st}: {body.get('error_description') or body.get('message') or text[:200]}")
    if body.get("error"):
        raise SigmaError(f"{body['error'].get('message')} (code {body['error'].get('code')})")
    return body.get("result") or {}


_tools_cache: dict = {}


def tools(force: bool = False) -> list[dict]:
    if not force and _tools_cache.get("at", 0) > time.time() - 300:
        return _tools_cache["tools"]
    ts = rpc("tools/list").get("tools", [])
    _tools_cache.update(tools=ts, at=time.time())
    return ts


def call(name: str, args: dict | None = None) -> dict:
    r = rpc("tools/call", {"name": name, "arguments": args or {}})
    text = "\n".join(c.get("text", "") if c.get("type") == "text" else json.dumps(c, ensure_ascii=False)
                     for c in r.get("content") or [])
    data = r.get("structuredContent")
    if data is None:
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    return {"text": text, "data": data, "error": bool(r.get("isError"))}


def status(check: bool = False) -> dict:
    c = load()
    d = {"connected": bool(c and c.get("refreshToken")), "url": base_url(c) if c else "",
         "connected_at": (c or {}).get("connectedAt"), "login": LOGIN.public(), "cred_file": str(CRED)}
    if d["connected"] and check:
        try:
            ts = tools(force=True)
            d["tools"] = len(ts)
            d["write"] = any(t["name"] == "apply_change" for t in ts)
        except SigmaError as e:
            d["error"] = str(e)
            d["connected"] = bool((load() or {}).get("refreshToken"))
    return d
