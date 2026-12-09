"""Личный кабинет на сайте: оплата без Telegram, вход по API-ключу.

Поток новой покупки:
  1. POST /checkout — создаём пользователя (почта), заявку topups и платёж ЮKassa.
     В return_url кладём одноразовый токен; его хэш хранится в topups.return_token_hash.
  2. ЮKassa возвращает человека на /pay/return/{topup}/{token} (страница Vue).
  3. POST /payments/return — сверяем токен, подтверждаем платёж, выпускаем ключ в router.cheap,
     выдаём сессию кабинета. Ключ одновременно и доступ к API, и пароль для входа.
"""

import hmac
import logging
import re
import secrets
import time
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.billing import BillingError, describe_key, reissue_key, restore_key, sync_user
from app.datetime_util import iso_utc
from app.db import pool
from app.history import HISTORY_PAGE, history_payload
from app.installer import InstallError, create_install_command
from app.mailer import enabled as mail_enabled
from app.mailer import send_login_email
from app.money import (
    bonus_tiers,
    min_topup_rub,
    min_topup_usd,
    referral_bonus_percent,
    rub_to_usd,
    topup_bonus,
    usd_price_rub,
)
from app.payments import ensure_web_key, recover_paid_topup, settle_payment
from app.settings_store import client_api_base, get_setting, public_base_url, support_username
from app.referrals import attribute_user, record_click, user_program_stats
from app.support import (
    claim_guest_messages,
    discard_images,
    ensure_guest_token,
    guest_id_for_token,
    guest_unread_count,
    list_guest_messages,
    list_messages,
    message_error_code,
    open_attachment,
    post_guest_message,
    post_user_message,
    set_support_email_notify,
    unread_count,
)
from app.support_media import read_upload_images
from app.telegram_link import bot_start_url
from app.usage_stats import usage_period_stats
from app.web_auth import key_hash, make_session, require_web_user
from app.yookassa import YooKassaError, create_payment, enabled as yookassa_enabled

router = APIRouter(tags=["web"])
log = logging.getLogger("app.web")

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RETURN_TOKEN_TTL = "24 hours"
_config_cache: dict | None = None
_config_cache_at = 0.0
_CONFIG_TTL_SEC = 10.0


class AmountIn(BaseModel):
    amount_usd: float | None = Field(default=None, gt=0, le=10_000)
    amount_rub: float | None = Field(default=None, gt=0, le=100_000)


class CheckoutIn(AmountIn):
    email: str = Field(min_length=3, max_length=200)
    referral: str = Field(default="", max_length=64)


class ReturnIn(BaseModel):
    topup: int = Field(gt=0)
    token: str = Field(min_length=10, max_length=200)


class LoginIn(BaseModel):
    key: str = Field(min_length=8, max_length=300)


class LinkLoginIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    referral: str = Field(default="", max_length=64)


class InstallIn(BaseModel):
    app: str = Field(min_length=1, max_length=32)
    os: str = Field(min_length=1, max_length=16)
    action: str = Field(default="setup", max_length=16)


class SupportMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class GuestSessionIn(BaseModel):
    token: str = Field(default="", max_length=200)


class GuestMessageIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    body: str = Field(min_length=1, max_length=4000)


class SupportClaimIn(BaseModel):
    token: str = Field(default="", max_length=200)


class SupportEmailNotifyIn(BaseModel):
    enabled: bool


class ReferralVisitIn(BaseModel):
    token: str = Field(min_length=1, max_length=64)
    visitor: str = Field(default="", max_length=128)


def invalidate_config_cache() -> None:
    global _config_cache, _config_cache_at
    _config_cache = None
    _config_cache_at = 0.0


def _config_payload() -> dict:
    global _config_cache, _config_cache_at
    now = time.monotonic()
    if _config_cache is not None and now - _config_cache_at < _CONFIG_TTL_SEC:
        return dict(_config_cache)
    price = usd_price_rub()
    payload = {
        "usd_price_rub": float(price),
        "min_topup_usd": float(min_topup_usd()),
        "min_topup_rub": float(min_topup_rub()),
        "bonuses": bonus_tiers(),
        "email_enabled": mail_enabled(),
        "sales_open": price > 0 and yookassa_enabled() and bool(public_base_url()),
        "api_base_url": client_api_base(),
        "support_email": (get_setting("offer_email") or get_setting("seller_email")).strip(),
        "support_username": support_username(),
        "bot_url": bot_start_url("web"),
    }
    _config_cache = payload
    _config_cache_at = now
    return dict(payload)


def _resolve_amount(body: AmountIn) -> tuple[Decimal, Decimal]:
    """Возвращает (рубли к оплате, доллары к зачислению).

    Вводил доллары — рубли округляем вверх до копейки, чтобы зачислить ровно столько.
    Вводил рубли — доллары считаем как в боте (вниз до цента).
    """
    price = usd_price_rub()
    if price <= 0 or not yookassa_enabled() or not public_base_url():
        raise HTTPException(status_code=402, detail="sales-closed")
    if body.amount_usd is not None:
        usd = Decimal(str(body.amount_usd)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rub = (usd * price).quantize(Decimal("0.01"), rounding=ROUND_UP)
    elif body.amount_rub is not None:
        rub = Decimal(str(body.amount_rub)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        usd = rub_to_usd(rub)
    else:
        raise HTTPException(status_code=400, detail="amount")
    if usd < min_topup_usd() or rub < min_topup_rub():
        raise HTTPException(status_code=402, detail="min-topup")
    return rub, usd


def _start_payment(user_id: int, rub: Decimal, usd: Decimal, email: str) -> dict:
    kopecks = int((rub * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    bonus_percent, bonus_usd = topup_bonus(usd)
    token = secrets.token_urlsafe(24)
    with pool.connection() as conn:
        created = conn.execute(
            """
            INSERT INTO topups (user_id, amount_kopecks, amount_usd, bonus_usd, return_token_hash)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (user_id, kopecks, usd, bonus_usd, key_hash(token)),
        ).fetchone()
    topup_id = int(created["id"])
    # token_urlsafe уже безопасен в пути; query не используем — ЮKassa так надёжнее.
    base = public_base_url()
    return_url = f"{base}/pay/return/{topup_id}/{token}"
    try:
        payment = create_payment(topup_id, rub, return_url, customer_email=email)
    except YooKassaError as exc:
        with pool.connection() as conn:
            conn.execute("UPDATE topups SET status = 'failed', decided_at = NOW() WHERE id = %s", (topup_id,))
        raise HTTPException(status_code=502, detail="yookassa") from exc
    with pool.connection() as conn:
        conn.execute("UPDATE topups SET payment_id = %s WHERE id = %s", (payment["id"], topup_id))
    return {
        "id": topup_id,
        "amount_rub": float(rub),
        "amount_usd": float(usd),
        "bonus_usd": float(bonus_usd),
        "bonus_percent": float(bonus_percent),
        "pay_url": payment["url"],
    }


def _user_row(user_id: int) -> dict:
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT id, telegram_id, email, balance_usd, offer_accepted_at, blocked_at, blocked_reason, created_at
            FROM users WHERE id = %s
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="unauthorized")
    return row


def _has_awaiting_supplier_topup(user_id: int) -> bool:
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT 1 FROM topups
            WHERE user_id = %s AND status = 'awaiting_supplier'
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    return row is not None


def _profile(user_id: int) -> dict:
    row = _user_row(user_id)
    blocked = row["blocked_at"] is not None
    awaiting_supplier = _has_awaiting_supplier_topup(user_id)
    key = None
    key_error = ""
    if not blocked:
        if ensure_web_key(user_id):
            try:
                sync_user(user_id)
            except Exception:
                log.exception("сверка user=%s при загрузке кабинета", user_id)
            try:
                key = describe_key(user_id)
            except BillingError as exc:
                key_error = exc.code
            # sync мог изменить balance_usd — перечитаем только при ключе.
            row = _user_row(user_id)
    if not key and not key_error and awaiting_supplier:
        key_error = "supplier"
    with pool.connection() as conn:
        stats = usage_period_stats(conn, user_id)
    key_frozen = bool(key and key.get("frozen"))
    referral = None
    if not blocked:
        percent = float(referral_bonus_percent())
        try:
            program = user_program_stats(user_id)
        except Exception:
            log.exception("реферальная программа user=%s", user_id)
            program = None
        if program is not None:
            base = public_base_url().rstrip("/")
            referral = {
                **program,
                "unlocked": True,
                "bonus_percent": percent,
                "site_url": f"{base}/?ref={program['token']}" if base else "",
            }
        else:
            # Блок в кабинете всегда есть: без оплаты — locked-состояние.
            referral = {
                "unlocked": False,
                "bonus_percent": percent,
                "token": "",
                "site_url": "",
                "visits": 0,
                "invited": 0,
                "payers": 0,
                "earned_usd": 0.0,
            }
    # referral после config — чтобы кэш настроек не перетёр поле.
    return {
        **_config_payload(),
        "id": int(row["id"]),
        "email": row["email"] or "",
        "balance_usd": float(row["balance_usd"]),
        "blocked": blocked,
        "blocked_reason": row["blocked_reason"] or "",
        "created_at": iso_utc(row["created_at"]),
        "key": key,
        "key_error": key_error,
        "key_frozen": key_frozen,
        "awaiting_supplier": awaiting_supplier,
        "spent_today_usd": stats["spent_today_usd"],
        "spent_month_usd": stats["spent_month_usd"],
        "spent_week_usd": stats["spent_week_usd"],
        "last_request_at": iso_utc(stats["last_request_at"]),
        "referral": referral,
    }


@router.get("/web/config")
def web_config() -> dict:
    return _config_payload()


@router.post("/web/checkout")
def checkout(body: CheckoutIn) -> dict:
    email = body.email.strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(status_code=400, detail="email")
    rub, usd = _resolve_amount(body)
    # Нажатие «Оплатить» на сайте — акцепт оферты, политики и согласия (п. 1.2 оферты).
    # Повторная оплата с той же почты должна попадать на того же пользователя, иначе балансы «разъедутся».
    is_new = False
    with pool.connection() as conn:
        existing = conn.execute(
            """
            SELECT id, blocked_at FROM users
            WHERE telegram_id IS NULL AND lower(email) = %s
            ORDER BY id ASC
            LIMIT 1
            """,
            (email,),
        ).fetchone()
        if existing is not None:
            if existing["blocked_at"] is not None:
                raise HTTPException(status_code=403, detail="blocked")
            user_id = int(existing["id"])
            conn.execute(
                """
                UPDATE users
                SET email = %s, offer_accepted_at = COALESCE(offer_accepted_at, NOW())
                WHERE id = %s
                """,
                (email, user_id),
            )
        else:
            created = conn.execute(
                """
                INSERT INTO users (telegram_id, email, offer_accepted_at)
                VALUES (NULL, %s, NOW())
                RETURNING id
                """,
                (email,),
            ).fetchone()
            user_id = int(created["id"])
            is_new = True
    if body.referral.strip():
        attribute_user(user_id, body.referral)
    # Новый аккаунт с checkout — сразу письмо со входом, даже если оплату бросят.
    if is_new:
        try:
            send_login_email(user_id, created=True)
        except Exception:
            log.exception("не удалось отправить welcome-письмо user=%s", user_id)
    return _start_payment(user_id, rub, usd, email)


@router.post("/web/payments/return")
def payment_return(body: ReturnIn) -> dict:
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT t.id, t.user_id, t.status, t.payment_id, t.return_token_hash,
                   t.amount_usd, t.bonus_usd,
                   t.created_at >= NOW() - (%s::text)::interval AS fresh
            FROM topups t WHERE t.id = %s
            """,
            (_RETURN_TOKEN_TTL, body.topup),
        ).fetchone()
    if row is None or not row["return_token_hash"]:
        raise HTTPException(status_code=404, detail="topup")
    if not hmac.compare_digest(row["return_token_hash"], key_hash(body.token)):
        raise HTTPException(status_code=403, detail="token")
    if not row["fresh"]:
        raise HTTPException(status_code=410, detail="expired")
    status = str(row["status"])
    user_id = int(row["user_id"])
    if status in ("pending", "awaiting_supplier") and row["payment_id"]:
        payment_id = str(row["payment_id"])
        try:
            result = settle_payment(payment_id)
        except BillingError as exc:
            log.warning("возврат с оплаты %s: %s", body.topup, exc.code)
            result = recover_paid_topup(body.topup, payment_id, user_id) if exc.code == "supplier" else status
        except YooKassaError as exc:
            log.warning("возврат с оплаты %s: %s", body.topup, exc.message)
            result = status
        except Exception:
            log.exception("возврат с оплаты %s", body.topup)
            result = recover_paid_topup(body.topup, payment_id, user_id)
        if result in {"credited", "already"}:
            status = "paid"
        elif result == "awaiting_supplier":
            status = "awaiting_supplier"
        elif result == "pending":
            # Вебхук мог уже зачислить параллельно — перечитаем статус.
            with pool.connection() as conn:
                again = conn.execute("SELECT status FROM topups WHERE id = %s", (body.topup,)).fetchone()
            if again and again["status"] == "paid":
                status = "paid"
            elif again and again["status"] == "awaiting_supplier":
                status = "awaiting_supplier"
    grant_access = status in ("paid", "awaiting_supplier")
    profile = _profile(user_id) if grant_access else None
    session = make_session(user_id) if grant_access else ""
    if status == "paid":
        # Ссылка возврата одноразовая после успешного входа — повторное открытие потребует ключ/письмо.
        with pool.connection() as conn:
            conn.execute(
                "UPDATE topups SET return_token_hash = '' WHERE id = %s AND status = 'paid'",
                (body.topup,),
            )
    return {
        "status": status,
        "session": session,
        "profile": profile,
        "amount_usd": float(row["amount_usd"]),
        "bonus_usd": float(row["bonus_usd"] or 0),
    }


@router.post("/web/login/link")
def login_by_link(body: LinkLoginIn) -> dict:
    """Вход по кнопке из письма — токен с ограниченным сроком; после входа сбрасывается."""
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT id FROM users
            WHERE email_login_hash <> '' AND email_login_hash = %s
              AND email_login_expires_at IS NOT NULL AND email_login_expires_at > NOW()
            """,
            (key_hash(body.token),),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="expired")
    user_id = int(row["id"])
    with pool.connection() as conn:
        conn.execute(
            """
            UPDATE users
            SET email_login_hash = '', email_login_expires_at = NULL
            WHERE id = %s
            """,
            (user_id,),
        )
    return {"session": make_session(user_id), "profile": _profile(user_id)}


@router.post("/web/login/email")
def login_by_email(body: EmailLoginIn) -> dict:
    """Вход по почте: находит или создаёт сайт-аккаунт и шлёт письмо со ссылкой."""
    email = body.email.strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(status_code=400, detail="email")
    if not mail_enabled():
        raise HTTPException(status_code=503, detail="mail")
    created = False
    with pool.connection() as conn:
        existing = conn.execute(
            """
            SELECT id, blocked_at FROM users
            WHERE telegram_id IS NULL AND lower(email) = %s
            ORDER BY id ASC
            LIMIT 1
            """,
            (email,),
        ).fetchone()
        if existing is not None:
            if existing["blocked_at"] is not None:
                raise HTTPException(status_code=403, detail="blocked")
            user_id = int(existing["id"])
        else:
            created = True
            row = conn.execute(
                """
                INSERT INTO users (telegram_id, email)
                VALUES (NULL, %s)
                RETURNING id
                """,
                (email,),
            ).fetchone()
            user_id = int(row["id"])
    if created and body.referral.strip():
        attribute_user(user_id, body.referral)
    if not send_login_email(user_id, created=created):
        raise HTTPException(status_code=503, detail="mail")
    return {"ok": True, "created": created}


@router.post("/web/login")
def login(body: LoginIn) -> dict:
    secret = body.key.strip()
    if not secret.startswith("sk-"):
        secret = f"sk-{secret}"
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT user_id FROM api_keys
            WHERE secret_hash = %s AND revoked_at IS NULL
            """,
            (key_hash(secret),),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="key")
    user_id = int(row["user_id"])
    return {"session": make_session(user_id), "profile": _profile(user_id)}


@router.get("/web/me")
def me(user_id: int = Depends(require_web_user)) -> dict:
    return _profile(user_id)


@router.get("/web/history")
def history(
    filter: str = "all",
    offset: int = 0,
    limit: int = HISTORY_PAGE,
    user_id: int = Depends(require_web_user),
) -> dict:
    _user_row(user_id)
    sync_user(user_id)
    return history_payload(user_id, filter, offset, limit)


@router.post("/web/topups")
def create_topup(body: AmountIn, user_id: int = Depends(require_web_user)) -> dict:
    row = _user_row(user_id)
    if row["blocked_at"] is not None:
        raise HTTPException(status_code=403, detail="blocked")
    rub, usd = _resolve_amount(body)
    with pool.connection() as conn:
        conn.execute(
            "UPDATE users SET offer_accepted_at = COALESCE(offer_accepted_at, NOW()) WHERE id = %s",
            (user_id,),
        )
    return _start_payment(user_id, rub, usd, str(row["email"] or ""))


@router.post("/web/topups/{topup_id}/check")
def check_topup(topup_id: int, user_id: int = Depends(require_web_user)) -> dict:
    with pool.connection() as conn:
        topup = conn.execute(
            "SELECT payment_id, status, amount_usd FROM topups WHERE id = %s AND user_id = %s",
            (topup_id, user_id),
        ).fetchone()
    if topup is None:
        raise HTTPException(status_code=404, detail="topup")
    status = str(topup["status"])
    if status in ("pending", "awaiting_supplier") and topup["payment_id"]:
        try:
            result = settle_payment(str(topup["payment_id"]))
        except (YooKassaError, BillingError):
            result = status
        if result in {"credited", "already"}:
            status = "paid"
        elif result == "awaiting_supplier":
            status = "awaiting_supplier"
    profile = _profile(user_id) if status == "paid" else None
    return {"status": status, "amount_usd": float(topup["amount_usd"]), "profile": profile}


@router.post("/web/install")
def install_command(body: InstallIn, user_id: int = Depends(require_web_user)) -> dict:
    try:
        return create_install_command(user_id, body.app, body.os, body.action)
    except InstallError as exc:
        status = {"unknown": 400, "blocked": 403, "no-key": 409, "no-site": 503}.get(exc.code, 502)
        raise HTTPException(status_code=status, detail=exc.code) from exc


@router.post("/web/keys/reissue")
def rotate_key(user_id: int = Depends(require_web_user)) -> dict:
    row = _user_row(user_id)
    try:
        result = reissue_key(user_id, int(row["telegram_id"]) if row["telegram_id"] else None)
    except BillingError as exc:
        status = {"blocked": 403, "offer": 403, "no-key": 409, "empty": 402, "supplier": 409}.get(exc.code, 502)
        raise HTTPException(status_code=status, detail=exc.code) from exc
    return {"secret": result["secret"], "profile": _profile(user_id)}


@router.post("/web/keys/restore")
def restore_access(user_id: int = Depends(require_web_user)) -> dict:
    """Возобновляет доступ по ключу после паузы из‑за отсутствия активности."""
    try:
        restore_key(user_id)
    except BillingError as exc:
        status = {
            "blocked": 403,
            "offer": 403,
            "no-key": 409,
            "not-frozen": 409,
            "empty": 402,
            "supplier": 409,
        }.get(exc.code, 502)
        raise HTTPException(status_code=status, detail=exc.code) from exc
    return {"profile": _profile(user_id)}


@router.post("/web/referral/visit")
def referral_visit(body: ReferralVisitIn) -> dict:
    """Клик по ?ref= на сайте — до регистрации."""
    ok = record_click(body.token, visitor_key=body.visitor.strip())
    if not ok:
        raise HTTPException(status_code=404, detail="token")
    return {"ok": True}


@router.get("/web/support/messages")
def support_messages(
    user_id: int = Depends(require_web_user),
    mark_seen: bool = True,
) -> dict:
    _user_row(user_id)
    return list_messages(user_id, mark_seen=mark_seen)


@router.get("/web/support/unread")
def support_unread(user_id: int = Depends(require_web_user)) -> dict:
    _user_row(user_id)
    return {"unread": unread_count(user_id)}


@router.post("/web/support/claim")
def support_claim(body: SupportClaimIn, user_id: int = Depends(require_web_user)) -> dict:
    """Переносит гостевой чат (токен из localStorage) в диалог авторизованного пользователя."""
    _user_row(user_id)
    try:
        merged = claim_guest_messages(user_id, body.token)
    except LookupError:
        raise HTTPException(status_code=401, detail="unauthorized") from None
    return {"merged": merged}


@router.post("/web/support/messages")
def support_send(body: SupportMessageIn, user_id: int = Depends(require_web_user)) -> dict:
    try:
        message = post_user_message(user_id, body.body)
    except LookupError:
        raise HTTPException(status_code=401, detail="unauthorized") from None
    except PermissionError:
        raise HTTPException(status_code=403, detail="blocked") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=message_error_code(exc)) from None
    return {"message": message}


@router.post("/web/support/messages/media")
async def support_send_media(
    user_id: int = Depends(require_web_user),
    body: str = Form(default=""),
    files: list[UploadFile] | None = File(default=None),
) -> dict:
    images = await _read_support_images(files)
    try:
        message = post_user_message(user_id, body, images)
    except LookupError:
        discard_images(images)
        raise HTTPException(status_code=401, detail="unauthorized") from None
    except PermissionError:
        discard_images(images)
        raise HTTPException(status_code=403, detail="blocked") from None
    except ValueError as exc:
        discard_images(images)
        raise HTTPException(status_code=400, detail=message_error_code(exc)) from None
    return {"message": message}


@router.get("/web/support/files/{attachment_id}")
def support_file(attachment_id: int, user_id: int = Depends(require_web_user)) -> FileResponse:
    opened = open_attachment(attachment_id, user_id=user_id)
    if opened is None:
        raise HTTPException(status_code=404, detail="file")
    path, mime, filename = opened
    return FileResponse(path, media_type=mime, filename=filename, headers={"Cache-Control": "private, no-store"})


@router.put("/web/support/email-notify")
def support_email_notify(body: SupportEmailNotifyIn, user_id: int = Depends(require_web_user)) -> dict:
    try:
        return set_support_email_notify(user_id, body.enabled)
    except LookupError:
        raise HTTPException(status_code=401, detail="unauthorized") from None


@router.post("/web/support/guest/session")
def support_guest_session(body: GuestSessionIn) -> dict:
    """Создаёт или подтверждает гостевой токен чата (хранится в localStorage)."""
    token = ensure_guest_token(body.token)
    return {"token": token}


@router.get("/web/support/guest/messages")
def support_guest_messages(token: str = "", mark_seen: bool = True) -> dict:
    if not token.strip():
        raise HTTPException(status_code=400, detail="guest-token")
    try:
        return list_guest_messages(token, mark_seen=mark_seen)
    except LookupError:
        raise HTTPException(status_code=404, detail="guest-token") from None


@router.get("/web/support/guest/unread")
def support_guest_unread(token: str = "") -> dict:
    if not token.strip():
        raise HTTPException(status_code=400, detail="guest-token")
    try:
        return {"unread": guest_unread_count(token)}
    except LookupError:
        raise HTTPException(status_code=404, detail="guest-token") from None


@router.post("/web/support/guest/messages")
def support_guest_send(body: GuestMessageIn) -> dict:
    try:
        message = post_guest_message(body.token, body.body)
    except LookupError:
        raise HTTPException(status_code=404, detail="guest-token") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=message_error_code(exc)) from None
    return {"message": message}


@router.post("/web/support/guest/messages/media")
async def support_guest_send_media(
    token: str = Form(default=""),
    body: str = Form(default=""),
    files: list[UploadFile] | None = File(default=None),
) -> dict:
    images = await _read_support_images(files)
    try:
        message = post_guest_message(token, body, images)
    except LookupError:
        discard_images(images)
        raise HTTPException(status_code=404, detail="guest-token") from None
    except ValueError as exc:
        discard_images(images)
        raise HTTPException(status_code=400, detail=message_error_code(exc)) from None
    return {"message": message}


@router.get("/web/support/guest/files/{attachment_id}")
def support_guest_file(attachment_id: int, token: str = "") -> FileResponse:
    if not token.strip():
        raise HTTPException(status_code=400, detail="guest-token")
    try:
        guest_id = guest_id_for_token(token)
    except LookupError:
        raise HTTPException(status_code=404, detail="guest-token") from None
    opened = open_attachment(attachment_id, guest_id=guest_id)
    if opened is None:
        raise HTTPException(status_code=404, detail="file")
    path, mime, filename = opened
    return FileResponse(path, media_type=mime, filename=filename, headers={"Cache-Control": "private, no-store"})


async def _read_support_images(files: list[UploadFile] | None) -> list[dict]:
    try:
        return await read_upload_images(files or [])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=message_error_code(exc)) from None
