import logging
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse

from app.api.admin import router as admin_router
from app.api.admin_proxy import router as admin_proxy_router
from app.api.products import router as products_router
from app.api.site import router as site_router
from app.api.support_bot import router as support_bot_router
from app.api.users import router as users_router
from app.api.web import router as web_router
from app.api.yookassa import router as yookassa_router
from app.billing import freeze_idle_keys, sync_all
from app.reminders import send_lifecycle_emails, send_offer_reminders
from app.config import settings
from app.db import ensure_schema, pool
from app.installer import bootstrap_script
from app.referrals import ensure_system_links
from app.settings_store import bootstrap_settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app.main")
_stop = threading.Event()
_IDLE_FREEZE_INTERVAL_SEC = 300
_WEB = Path(__file__).resolve().parent / "web"
_SETUP_DIR = _WEB / "downloads" / "setup"
_SETUP_NAME = re.compile(r"aimarket-[a-z0-9-]+-(windows|macos)\.zip|setup-aimarket-[a-z0-9-]+\.sh")
# Старые ссылки с языком в имени (из писем, закладок и бота) ведут на общий файл.
_LEGACY_SETUP_NAME = re.compile(r"(aimarket-[a-z0-9-]+-(?:windows|macos)|setup-aimarket-[a-z0-9-]+)-(?:ru|en)(\.zip|\.sh)")
_INSTALL_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")
_INSTALL_EXPIRED_PS = (
    "Write-Host 'aimarket: this setup command has expired. Get a new one on the setup page.' -ForegroundColor Red\n"
    "Write-Host 'aimarket: команда установки устарела. Скопируйте новую на странице подключения.' -ForegroundColor Red\n"
)
_INSTALL_EXPIRED_SH = (
    "printf '%s\\n' 'aimarket: this setup command has expired. Get a new one on the setup page.' >&2\n"
    "printf '%s\\n' 'aimarket: команда установки устарела. Скопируйте новую на странице подключения.' >&2\n"
    "exit 1\n"
)
def _sync_loop() -> None:
    _stop.wait(5)
    while not _stop.is_set():
        try:
            sync_all()
        except Exception:
            log.exception("сверка балансов с router.cheap")
        _stop.wait(max(15, settings.sync_interval_sec))


def _reminder_loop() -> None:
    _stop.wait(30)
    while not _stop.is_set():
        try:
            send_offer_reminders()
        except Exception:
            log.exception("напоминания об оферте")
        try:
            send_lifecycle_emails()
        except Exception:
            log.exception("письма жизненного цикла")
        _stop.wait(120)


def _idle_freeze_loop() -> None:
    _stop.wait(60)
    while not _stop.is_set():
        try:
            n = freeze_idle_keys()
            if n:
                log.info("заморожено неактивных ключей: %s", n)
        except Exception:
            log.exception("заморозка неактивных ключей")
        _stop.wait(_IDLE_FREEZE_INTERVAL_SEC)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not settings.bot_internal_token:
        log.warning("BOT_INTERNAL_TOKEN не задан — бот не сможет звать API")
    if not settings.admin_password:
        log.warning("ADMIN_PASSWORD не задан — вход в админку закрыт")
    if not settings.yookassa_shop_id or not settings.yookassa_secret_key:
        log.warning("YOOKASSA_SHOP_ID или YOOKASSA_SECRET_KEY не заданы — оплата закрыта")
    ensure_schema()
    bootstrap_settings()
    ensure_system_links()
    threading.Thread(target=_sync_loop, name="balance-sync", daemon=True).start()
    threading.Thread(target=_reminder_loop, name="offer-reminders", daemon=True).start()
    threading.Thread(target=_idle_freeze_loop, name="idle-freeze", daemon=True).start()
    yield
    _stop.set()
    pool.close()


app = FastAPI(title=settings.app_name, lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/i/{token}")
def install_script(token: str, request: Request) -> PlainTextResponse:
    found = bootstrap_script(token) if _INSTALL_TOKEN.fullmatch(token) else None
    headers = {"Cache-Control": "no-store"}
    if found is None:
        powershell = "powershell" in request.headers.get("user-agent", "").lower()
        body = _INSTALL_EXPIRED_PS if powershell else _INSTALL_EXPIRED_SH
        return PlainTextResponse(body, headers=headers)
    return PlainTextResponse(found[1], headers=headers)


@app.get("/downloads/setup/{name}", response_model=None)
def download_setup(name: str) -> FileResponse | RedirectResponse:
    legacy = _LEGACY_SETUP_NAME.fullmatch(name)
    if legacy is not None:
        return RedirectResponse(f"/downloads/setup/{legacy.group(1)}{legacy.group(2)}", status_code=301)
    if _SETUP_NAME.fullmatch(name) is None:
        raise HTTPException(status_code=404, detail="not found")
    path = _SETUP_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="not found")
    media = "application/zip" if name.endswith(".zip") else "text/x-sh"
    return FileResponse(path, filename=name, media_type=media)


app.include_router(site_router, prefix="/api")
app.include_router(web_router, prefix="/api")
app.include_router(products_router, prefix="/api")
app.include_router(users_router, prefix="/api")
app.include_router(support_bot_router, prefix="/api")
app.include_router(admin_router, prefix="/api/admin")
app.include_router(admin_proxy_router, prefix="/api/admin")
app.include_router(yookassa_router, prefix="/api/yookassa")
