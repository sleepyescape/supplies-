"""Packaged Windows entry point. No external Python, PATH or .env needed."""
import asyncio
import ctypes
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "Snabzhenets"
PORT = 18237
HOME = f"http://127.0.0.1:{PORT}/#/host"


def configure():
    DATA.mkdir(parents=True, exist_ok=True)
    os.chdir(DATA)
    key = DATA / "session.key"
    if not key.exists():
        with key.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(48))
    secret = key.read_text(encoding="ascii").strip()
    if len(secret) < 48:
        raise RuntimeError("session.key")
    # Keep packaged configuration isolated from an unrelated project on this PC.
    os.environ.update(ENV_FILE=str(ROOT / "unused.env"), SECRET_KEY=secret,
                      BASE_URL=HOME.split("/#")[0], DATABASE_URL="sqlite:///./data/app.db",
                      OPENAI_API_KEY="", OPENAI_BASE_URL="https://api.proxyapi.ru/v1",
                      LLM_MODEL="openai/gpt-5.4-mini", LLM_MODEL_FAST="openai/gpt-5.4-nano",
                      LLM_REASONING_EFFORT="", LLM_MONTHLY_BUDGET_RUB="300", USD_RUB="100",
                      YANDEX_MAPS_API_KEY="", TWOGIS_API_KEY="", DADATA_API_KEY="", OSM_SEARCH="true",
                      MAX_BOT_TOKEN="", TELEGRAM_BOT_TOKEN="", MAX_DAILY_LIMIT="20", SELL_DAILY_LIMIT="10",
                      MAX_MIN_GAP_SEC="240", WORK_HOURS="9-19", WORKER_ENABLED="1", WORKER_INTERVAL_SEC="60")
    # Avoid forwarding any inherited API secrets or base URLs to helper processes.
    for name in list(os.environ):
        if name.startswith(("OPENAI_", "TUNNEL_")) and name not in ("OPENAI_API_KEY", "OPENAI_BASE_URL"):
            del os.environ[name]


def listen(port):
    sock = socket.socket()
    sock.bind(("127.0.0.1", port))
    sock.listen()
    sock.setblocking(False)
    return sock


def trust_windows_certificates():
    """Use the certificates Windows trusts. Antivirus HTTPS scanning (Kaspersky, ESET…) and corporate
    networks add their own root certificate there; the bundled certifi list doesn't know it, and every
    request to ProxyAPI then failed with a certificate error."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass  # fall back to the bundled list


def main():
    trust_windows_certificates()
    control = listen(PORT)
    gateway = listen(18238)
    configure()
    from app.desktop import install, Tunnel, app
    import uvicorn
    tunnel = Tunnel(ROOT / "cloudflared.exe", gateway.getsockname()[1], DATA / "domain.dat")
    tunnel.resume()
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False, ws="none",
                                          server_header=False, log_config=None, log_level="error",
                                          timeout_graceful_shutdown=10))
    install(PORT, tunnel, lambda: setattr(server, "should_exit", True))

    def open_browser():
        while not server.started and not server.should_exit:
            time.sleep(.1)
        if server.started:
            try:
                os.startfile(HOME)
            except OSError:
                ctypes.windll.user32.MessageBoxW(None, "Откройте в браузере " + HOME, "Снабженец", 64)

    threading.Thread(target=open_browser, daemon=True).start()
    try:
        # Keep the laptop awake while the server is running, without forcing the screen on.
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        asyncio.run(server.serve(sockets=[control, gateway]))
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        tunnel.stop(closing=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        import traceback
        trace = traceback.extract_tb(exc.__traceback__)
        diagnostic = type(exc).__name__ + "\n" + "\n".join(f"{Path(x.filename).name} {x.lineno} {x.name}" for x in trace)
        (DATA / "startup-error.txt").write_text(diagnostic, encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(None, "Не удалось открыть приложение. Проверьте, свободны ли порты 18237 и 18238. "
                                        "Код ошибки в %LOCALAPPDATA%\\Snabzhenets\\startup-error.txt",
                                        "Снабженец", 16)
        sys.exit(1)
