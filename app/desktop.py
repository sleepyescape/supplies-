"""Private, one-account Windows edition. Never mounted by a normal server."""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import llm
from .config import settings
from .db import SessionLocal, init_db
from .main import app, current_user, db
from .models import User, DesktopKeys
from .security import decrypt, encrypt

LIFETIME = 15 * 60


class Tunnel:
    """The host-only control port is never the target of the tunnel."""

    def __init__(self, path: Path, port: int, config=None):
        self.config = config
        self.binary = path
        self.port = port
        self.process = None
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        self.url = ""
        self.ticket = ""
        self.deadline = 0
        self.device = secrets.token_urlsafe(32)

    def permanent(self, hostname, saved=None):
        hostname = hostname.lower().strip().removeprefix("https://").rstrip("/")
        if len(hostname) > 250 or not re.fullmatch(r"(?:(?!-)[a-z0-9-]{1,63}(?<!-)\.)+[a-z]{2,63}", hostname):
            raise ValueError("Укажите домен без пути и номера порта")
        if hostname.endswith((".trycloudflare.com", ".local", ".localhost")):
            raise ValueError("Укажите постоянный домен")
        with self.lock:
            self.stop()
            self.url = "https://" + hostname
            if saved:
                self.device = saved
            if self.config:
                self.config.write_text(encrypt(json.dumps([hostname, self.device])), encoding="ascii")

    def resume(self):
        if self.config and self.config.exists():
            host, device = json.loads(decrypt(self.config.read_text(encoding="ascii")))
            self.permanent(host, device)

    def start(self):
        with self.lock:
            if self.url and (self.process is None or self.process.poll() is None):
                return
            self.stop()
            found = threading.Event()
            ready = threading.Event()
            result = []
            proc = self.process = subprocess.Popen(
                [str(self.binary), "tunnel", "--no-autoupdate", "--protocol", "http2",
                 "--url", f"http://127.0.0.1:{self.port}"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            def read():
                for raw in proc.stdout:
                    m = re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com\b", raw)
                    if m and not result:
                        result.append(m.group().decode())
                        found.set()
                    if b"Registered tunnel connection" in raw:
                        ready.set()
                found.set()
                ready.set()
                with self.lock:
                    if self.process is proc:
                        self.reset()
                        self.process = None

            threading.Thread(target=read, daemon=True).start()
            if found.wait(35) and result and ready.wait(22) and proc.poll() is None:
                self.url = result[0]
                return
            self.stop()
            raise OSError("Tunnel unavailable")

    def issue(self):
        with self.lock:
            if not self.url:
                raise RuntimeError("Not connected")
            self.deadline = time.monotonic() + LIFETIME
            self.ticket = secrets.token_urlsafe(32)
            return self.url + "/#/invite/" + self.ticket

    def redeem(self, value: str):
        with self.lock:
            if not (self.url and self.ticket and time.monotonic() < self.deadline
                    and value.isascii() and secrets.compare_digest(value, self.ticket)):
                return None
            self.ticket = ""
            return self.device

    def stop(self, *, closing=False):
        with self.lock:
            if self.config and not closing:
                self.config.unlink(missing_ok=True)
            self.reset()
            proc, self.process = self.process, None
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


class HostSettings(BaseModel):
    domain: str = Field("", max_length=255)
    operator: str = Field("", max_length=750)


class KeysIn(BaseModel):
    proxy: str = Field("", max_length=512)
    dadata: str = Field("", max_length=512)
    clear_proxy: bool = False
    clear_dadata: bool = False
    budget: int = Field(300, ge=1, le=2500)


def apply_keys(row):
    settings.openai_api_key = decrypt(row.proxy) if row else ""
    settings.dadata_api_key = decrypt(row.dadata) if row else ""
    settings.llm_monthly_budget_rub = row.budget if row else 300
    llm.set_llm(None)


def has_user():
    with SessionLocal() as s:
        return s.scalar(select(User.id).limit(1)) is not None


def key_status():
    return {"proxy": bool(settings.openai_api_key), "dadata": bool(settings.dadata_api_key),
            "budget": settings.llm_monthly_budget_rub}


def store_keys(data: KeysIn, user: User, s):
    row = s.get(DesktopKeys, user.id) or DesktopKeys(user_id=user.id, proxy="", dadata="")
    for name in ("proxy", "dadata"):
        value = getattr(data, name).strip()
        if getattr(data, "clear_" + name):
            setattr(row, name, "")
        elif value:
            if not re.fullmatch(r"[!-~]{12,512}", value):
                raise HTTPException(400, "Проверьте ключ. В нём не должно быть пробелов и переносов строки.")
            setattr(row, name, encrypt(value))
    row.budget = data.budget
    s.add(row)
    s.commit()
    apply_keys(row)
    return key_status()


def error(message, status=403):
    return JSONResponse({"error": message}, status_code=status, headers={"Cache-Control": "no-store"})


class Gate:
    def __init__(self, control_port, tunnel: Tunnel):
        self.local = f"127.0.0.1:{control_port}"
        self.port = control_port
        self.tunnel = tunnel
        self.attempts = deque()
        self.registration = asyncio.Lock()

    async def dispatch(self, req: Request, call_next):
        path = req.scope["path"]
        port = req.scope["server"][1]
        local = port == self.port
        expected = "http://" + self.local if local else self.tunnel.url
        host = req.headers.get("host", "")
        if (not local and (port != self.tunnel.port or not expected or
                           req.headers.get("x-forwarded-proto") != "https")):
            return error("Доступ закрыт")
        if expected != ("http://" if local else "https://") + host:
            return error("Недопустимый адрес")
        if req.method not in ("GET", "HEAD") and req.headers.get("origin") != expected:
            return error("Запрос с другого сайта запрещён")
        if path.startswith(("/docs", "/openapi", "/redoc")):
            return error("Недоступно", 404)
        if path.startswith("/api/host") and (not local or req.headers.get("x-snab") != "1"):
            return error("Только на ноутбуке")
        if not local and path.startswith("/api/") and path != "/api/pair":
            if req.cookies.get("__Host-snab-device") != self.tunnel.device:
                return error("Откройте свежую ссылку с ноутбука.", 428)
        if path.rstrip("/") in ("/api/register", "/api/login") and req.method == "POST":
            now = time.monotonic()
            while self.attempts and self.attempts[0] < now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 8:
                return error("Слишком много попыток. Подождите минуту.", 429)
            self.attempts.append(now)
        if path.rstrip("/") == "/api/register":
            async with self.registration:
                if has_user():
                    return error("Аккаунт уже создан. Войдите по почте и паролю.", 409)
                res = await call_next(req)
        else:
            res = await call_next(req)
        if path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
        if path.rstrip("/") == "/api/me" and req.method == "DELETE" and res.status_code == 200:
            apply_keys(None)
            self.tunnel.device = secrets.token_urlsafe(32)
            self.tunnel.ticket = ""
            if self.tunnel.config and self.tunnel.config.exists():
                self.tunnel.config.unlink()
        if not local:
            cookies = res.headers.getlist("set-cookie")
            if cookies:
                del res.headers["set-cookie"]
                for value in cookies:
                    res.headers.append("set-cookie", value if "; secure" in value.lower() else value + "; Secure")
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'")
        return res


def install(port, tunnel: Tunnel, quit_app):
    init_db()
    with SessionLocal() as s:
        apply_keys(s.scalar(select(DesktopKeys).join(User)))
    gate = Gate(port, tunnel)
    operator_path = Path("data/operator.txt")

    def operator_info():
        return operator_path.read_text(encoding="utf-8") if operator_path.exists() else ""
    app.middleware("http")(gate.dispatch)
    app.state.desktop = True

    @app.get("/api/host")
    def host():
        return {"active": bool(tunnel.url), "registered": has_user(), "operator": operator_info(),
                "domain": tunnel.url if tunnel.url and not tunnel.process else ""}

    @app.put("/api/host/settings")
    def host_settings(data: HostSettings):
        domain = data.domain.strip()
        if domain and domain.rstrip("/") != tunnel.url:
            try:
                tunnel.permanent(domain)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        elif not domain and tunnel.url and not tunnel.process:
            tunnel.stop()
        operator_path.parent.mkdir(exist_ok=True)
        operator_path.write_text(data.operator.strip(), encoding="utf-8")
        return {"ok": True}

    @app.post("/api/host/invite")
    def invite():
        try:
            tunnel.start()
            return {"link": tunnel.issue(), "seconds": LIFETIME}
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, "Не удалось открыть туннель Cloudflare. Проверьте интернет и доступность сервиса. На ноутбуке можно работать локально.") from exc

    @app.post("/api/host/stop")
    def stop():
        tunnel.stop()
        return {"ok": True}

    @app.post("/api/host/quit")
    def quit_server():
        tunnel.stop(closing=True)
        quit_app()
        return {"ok": True}

    @app.post("/api/pair")
    def pair(req: Request):
        if req.scope["server"][1] != tunnel.port:
            raise HTTPException(403, "Приглашение можно открыть только по внешней ссылке.")
        device = tunnel.redeem(req.headers.get("x-invitation", ""))
        if not device:
            raise HTTPException(403, "Ссылка уже использована или устарела. Попросите новую на ноутбуке.")
        res = JSONResponse({"registered": has_user()})
        res.set_cookie("__Host-snab-device", device, secure=True, httponly=True, samesite="lax", max_age=30*86400)
        return res

    @app.get("/api/keys")
    def keys(user: User = Depends(current_user)):
        return key_status()

    @app.put("/api/keys")
    def update_keys(data: KeysIn, user: User = Depends(current_user), s=Depends(db)):
        return store_keys(data, user, s)

    @app.post("/api/keys/test")
    def check_keys(user: User = Depends(current_user)):
        if not llm.llm_configured():
            raise HTTPException(400, "Сначала сохраните ключ ProxyAPI.")
        try:
            for fast in [True, False]:
                result = llm.get_llm().json("test", 'Return JSON {"ok":true}', "Test JSON", fast=fast)
                if result.get("ok") is not True:
                    raise HTTPException(400, "Модель не подтвердила формат ответа.")
        except (llm.BudgetExceeded, llm.ProviderError) as exc:
            raise HTTPException(400, str(exc)) from exc
        except llm.LLMError as exc:
            raise HTTPException(400, "Проверьте ключ, баланс ProxyAPI и доступность GPT-5.4 mini и nano.") from exc
        if settings.dadata_api_key:
            from .search.dadata import DaDataProvider
            try:
                DaDataProvider(settings.dadata_api_key).search("Сбербанк", "Москва", limit=1)
            except Exception as exc:
                raise HTTPException(400, "ИИ работает. Проверьте ключ и доступность DaData.") from exc
        return key_status()
