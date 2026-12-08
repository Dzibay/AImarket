import hashlib
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal

from app.datetime_util import iso_utc
from app.db import pool
from app.money import (
    key_rate,
    real_units_to_api_units,
    real_units_to_api_usd,
    supplier_api_usd_rate,
    units_to_usd,
)
from app.telegram_link import notify_key_frozen_async
from app.upstream import UpstreamError, upstream
from app.usage_logs import parse_usage_log
from app.usage_stats import usage_period_stats

log = logging.getLogger("app.billing")
billing_lock = threading.RLock()
_user_sync_at: dict[int, float] = {}
_USER_SYNC_MIN_SEC = 45
_NOTIFY_MAX_AGE_SEC = 1200


class BillingError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


IDLE_FREEZE_DAYS = 14


def sync_all() -> None:
    try:
        rebalance_key_rates()
    except Exception:
        log.exception("не удалось пересчитать ключи по курсу")
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT user_id, upstream_id
            FROM api_keys
            WHERE revoked_at IS NULL
              AND upstream_id IS NOT NULL
              AND frozen_at IS NULL
            """
        ).fetchall()
    for row in rows:
        # Блокировка на один ключ, а не на весь проход: иначе зачисления ждут всю сверку.
        with billing_lock:
            try:
                _sync_key(int(row["user_id"]), int(row["upstream_id"]))
            except Exception:
                log.exception("не удалось сверить ключ user=%s", row["user_id"])
    from app.notifications import check_low_balance_users

    check_low_balance_users()


def ensure_all_limit_by_wallet_charge() -> dict:
    """Включает limit_by_wallet_charge на всех активных ключах у поставщика."""
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT upstream_id
            FROM api_keys
            WHERE revoked_at IS NULL
              AND upstream_id IS NOT NULL
            ORDER BY id
            """
        ).fetchall()
    checked = 0
    updated = 0
    missing = 0
    errors: list[str] = []
    with billing_lock:
        for row in rows:
            upstream_id = int(row["upstream_id"])
            checked += 1
            try:
                token = upstream.get_token(upstream_id)
                if token is None:
                    missing += 1
                    continue
                if upstream.ensure_limit_by_wallet_charge(upstream_id, token):
                    updated += 1
            except UpstreamError as exc:
                errors.append(f"{upstream_id}: {exc.message}")
                log.warning(
                    "ensure limit_by_wallet_charge id=%s: %s",
                    upstream_id,
                    exc.message,
                )
            except Exception as exc:
                errors.append(f"{upstream_id}: {exc}")
                log.exception("ensure limit_by_wallet_charge id=%s", upstream_id)
    return {
        "checked": checked,
        "updated": updated,
        "missing": missing,
        "errors": errors[:20],
        "error_count": len(errors),
    }


def rebalance_key_rates() -> dict:
    """Переводит ключи на текущий курс API-$ из админки.

    Квота у router.cheap списывается в реальных $, поэтому remain_quota = баланс клиента / курс.
    Ключам, выставленным по другому курсу (или ещё до перехода — quota_rate IS NULL),
    квота пересчитывается от локального баланса клиента: баланс в API-$ не меняется.
    """
    rate = supplier_api_usd_rate()
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id
            FROM api_keys
            WHERE revoked_at IS NULL
              AND upstream_id IS NOT NULL
              AND quota_rate IS DISTINCT FROM %s
            ORDER BY id
            """,
            (rate,),
        ).fetchall()
    updated = 0
    errors = 0
    for row in rows:
        with billing_lock:
            try:
                if _rebalance_key(int(row["id"]), int(row["user_id"]), rate):
                    updated += 1
            except UpstreamError as exc:
                errors += 1
                log.warning("ключ id=%s не пересчитан по курсу %s: %s", row["id"], rate, exc.message)
            except Exception:
                errors += 1
                log.exception("ключ id=%s не пересчитан по курсу %s", row["id"], rate)
    if updated or errors:
        log.info("пересчёт ключей по курсу %s: обновлено %s, ошибок %s", rate, updated, errors)
    return {"rate": float(rate), "checked": len(rows), "updated": updated, "errors": errors}


def _rebalance_key(key_id: int, user_id: int, rate: Decimal) -> bool:
    with pool.connection() as conn:
        key = conn.execute(
            """
            SELECT id, upstream_id, frozen_at, quota_rate
            FROM api_keys
            WHERE id = %s AND revoked_at IS NULL AND upstream_id IS NOT NULL
            """,
            (key_id,),
        ).fetchone()
    if key is None or (key["quota_rate"] is not None and Decimal(key["quota_rate"]) == rate):
        return False
    if key["frozen_at"] is not None:
        # Квота у поставщика уже 0, баланс лежит локально — восстановление выставит по курсу.
        _set_key_rate(key_id, rate)
        return True
    upstream_id = int(key["upstream_id"])
    # Сначала досчитываем расход по старому курсу (у старых ключей — 1:1),
    # чтобы запросы до переключения не попали в журнал по новому курсу.
    _sync_key(user_id, upstream_id, force=True)
    _user_sync_at[user_id] = time.monotonic()
    with pool.connection() as conn:
        still = conn.execute(
            "SELECT frozen_at, revoked_at FROM api_keys WHERE id = %s",
            (key_id,),
        ).fetchone()
    if still is None or still["revoked_at"] is not None:
        return False
    if still["frozen_at"] is not None:
        _set_key_rate(key_id, rate)
        return True
    # Квоту выставляем от локального баланса сервиса (ему верим), уже в реальных $.
    balance = max(_balance(user_id), Decimal(0))
    updated = upstream.update_quota(upstream_id, balance, rate)
    _set_key_rate(key_id, rate)
    _set_key_quota(key_id, updated)
    with pool.connection() as conn:
        conn.execute("UPDATE users SET balance_usd = %s WHERE id = %s", (updated, user_id))
    log.info(
        "ключ id=%s user=%s: курс %s → %s, баланс %.4f API-$",
        key_id,
        user_id,
        key["quota_rate"] if key["quota_rate"] is not None else "1 (старый)",
        rate,
        updated,
    )
    return True


def sync_user(user_id: int, *, force: bool = False) -> None:
    if not force:
        now = time.monotonic()
        last = _user_sync_at.get(user_id, 0.0)
        if now - last < _USER_SYNC_MIN_SEC:
            return
    with billing_lock:
        if not force:
            now = time.monotonic()
            last = _user_sync_at.get(user_id, 0.0)
            if now - last < _USER_SYNC_MIN_SEC:
                return
        with pool.connection() as conn:
            row = conn.execute(
                """
                SELECT upstream_id, frozen_at
                FROM api_keys
                WHERE user_id = %s AND revoked_at IS NULL AND upstream_id IS NOT NULL
                """,
                (user_id,),
            ).fetchone()
        if row is None:
            return
        if row["frozen_at"] is not None:
            return
        _sync_key(user_id, int(row["upstream_id"]), force=force)
        _user_sync_at[user_id] = time.monotonic()


def block_user(user_id: int, reason: str = "") -> None:
    with billing_lock:
        if not _user_exists(user_id):
            raise BillingError("user")
        if _is_blocked(user_id):
            return
        sync_user(user_id, force=True)
        key = _active_key(user_id)
        if key is not None:
            try:
                upstream.disable_key(int(key["upstream_id"]))
            except UpstreamError as exc:
                _reraise(exc)
        with pool.connection() as conn:
            conn.execute(
                "UPDATE users SET blocked_at = NOW(), blocked_reason = %s WHERE id = %s",
                (reason.strip()[:500], user_id),
            )


def unblock_user(user_id: int) -> None:
    with billing_lock:
        if not _user_exists(user_id):
            raise BillingError("user")
        if not _is_blocked(user_id):
            return
        key = _active_key(user_id)
        if key is not None:
            try:
                upstream.enable_key(int(key["upstream_id"]))
            except UpstreamError as exc:
                _reraise(exc)
        with pool.connection() as conn:
            conn.execute(
                "UPDATE users SET blocked_at = NULL, blocked_reason = '' WHERE id = %s",
                (user_id,),
            )


def add_usd(
    user_id: int,
    amount: Decimal,
    kind: str,
    note: str,
    amount_kopecks: int = 0,
    *,
    activate_frozen: bool = True,
) -> Decimal:
    """Начисляет USD на баланс.

    activate_frozen=False — при замороженном ключе только локальный баланс
    (ключ остаётся на паузе, квота у поставщика не трогается). Нужно для
    реферальных бонусов: пригласивший мог давно не пользоваться сервисом.
    """
    if amount <= 0:
        raise BillingError("empty")
    with billing_lock:
        if note:
            with pool.connection() as conn:
                existing = conn.execute(
                    "SELECT id FROM ledger WHERE kind = 'topup' AND note = %s",
                    (note,),
                ).fetchone()
            if existing is not None:
                return _balance(user_id)
        key = _active_key(user_id)
        frozen = key is not None and key.get("frozen_at") is not None
        # Замороженный ключ + только локальное начисление: не синкаем и не трогаем pool/upstream.
        if frozen and not activate_frozen:
            updated = (_balance(user_id) + amount).quantize(Decimal("0.0001"))
            from app.notifications import clear_low_balance_alert

            clear_low_balance_alert(user_id)
            _set_balance(user_id, updated, kind, note, amount_kopecks, amount)
            return updated

        sync_user(user_id, force=True)
        _ensure_pool(amount, user_id)
        key = _active_key(user_id)
        if key is None:
            updated = (_balance(user_id) + amount).quantize(Decimal("0.0001"))
        else:
            if key.get("frozen_at") is not None:
                # Пополнение снова активирует ключ: квота = локальный остаток + сумма.
                local = _balance(user_id)
                target = (local + amount).quantize(Decimal("0.0001"))
                rate = supplier_api_usd_rate()
                try:
                    updated = upstream.update_quota(int(key["upstream_id"]), target, rate)
                except UpstreamError as exc:
                    _reraise(exc)
                _set_key_rate(int(key["id"]), rate)
                _clear_frozen(int(key["id"]))
            else:
                try:
                    updated = upstream.add_quota(
                        int(key["upstream_id"]), amount, key_rate(key.get("quota_rate"))
                    )
                except UpstreamError as exc:
                    _reraise(exc)
            _set_key_quota(int(key["id"]), updated)
            from app.notifications import clear_limit_alert

            clear_limit_alert(int(key["id"]))
        from app.notifications import clear_low_balance_alert

        clear_low_balance_alert(user_id)
        _set_balance(user_id, updated, kind, note, amount_kopecks, amount)
        return updated


def adjust_usd(user_id: int, delta: Decimal, note: str = "") -> Decimal:
    """Изменить баланс на delta (+ начислить / − списать). Не уходит ниже 0."""
    delta = Decimal(delta).quantize(Decimal("0.01"))
    if delta == 0:
        raise BillingError("empty")
    with billing_lock:
        with pool.connection() as conn:
            exists = conn.execute("SELECT id FROM users WHERE id = %s", (user_id,)).fetchone()
        if exists is None:
            raise BillingError("user")
        sync_user(user_id, force=True)
        current = _balance(user_id)
        if delta > 0:
            _ensure_pool(delta, user_id)
            updated = (current + delta).quantize(Decimal("0.0001"))
            kind = "credit"
            ledger_amount = delta
        else:
            updated = (current + delta).quantize(Decimal("0.0001"))
            if updated < 0:
                updated = Decimal("0.0000")
            ledger_amount = (updated - current).quantize(Decimal("0.0001"))
            if ledger_amount == 0:
                raise BillingError("balance")
            kind = "adjust"
        key = _active_key(user_id)
        if key is not None:
            if key.get("frozen_at") is not None and delta < 0:
                # Замороженный ключ: локальное списание без квоты у поставщика.
                pass
            else:
                rate = supplier_api_usd_rate()
                try:
                    updated = upstream.update_quota(int(key["upstream_id"]), updated, rate)
                except UpstreamError as exc:
                    _reraise(exc)
                _set_key_rate(int(key["id"]), rate)
                _set_key_quota(int(key["id"]), updated)
                if key.get("frozen_at") is not None and updated > 0:
                    _clear_frozen(int(key["id"]))
            ledger_amount = (updated - current).quantize(Decimal("0.0001"))
            if ledger_amount == 0:
                raise BillingError("empty")
            kind = "credit" if ledger_amount > 0 else "adjust"
            if ledger_amount > 0:
                from app.notifications import clear_limit_alert

                clear_limit_alert(int(key["id"]))
        if ledger_amount > 0:
            from app.notifications import clear_low_balance_alert

            clear_low_balance_alert(user_id)
        stamp_note = note.strip() or (
            "начисление из админки" if ledger_amount > 0 else "списание из админки"
        )
        _set_balance(user_id, updated, kind, stamp_note, 0, ledger_amount)
        if ledger_amount < 0:
            from app.payment_buckets import apply_spend

            apply_spend(user_id, abs(ledger_amount))
        return updated



def issue_key(user_id: int, telegram_id: int | None) -> dict:
    with billing_lock:
        _require_not_blocked(user_id)
        _require_offer(user_id)
        if _active_key(user_id) is not None:
            raise BillingError("key-exists")
        amount = _balance(user_id)
        if amount <= 0:
            raise BillingError("balance")
        _ensure_pool(Decimal(0), user_id)
        name = _key_name(user_id, telegram_id)
        rate = supplier_api_usd_rate()
        try:
            upstream_id, secret = upstream.create_child_key(name, amount, rate)
        except UpstreamError as exc:
            _reraise(exc)
        created_at = _store_key(user_id, name, secret, upstream_id, amount, rate)
        key = _active_key(user_id)
        stats = _key_stats(user_id, int(key["id"]), upstream_id, amount, rate) if key else {}
        return {
            "secret": secret,
            "base_url": _base_url(),
            "balance_usd": float(amount),
            "created_at": created_at.isoformat(),
            **stats,
        }


def reissue_key(user_id: int, telegram_id: int | None) -> dict:
    with billing_lock:
        _require_not_blocked(user_id)
        _require_offer(user_id)
        key = _active_key(user_id)
        if key is None:
            raise BillingError("no-key")
        upstream_id = int(key["upstream_id"])
        frozen = key.get("frozen_at") is not None
        if frozen:
            amount = _balance(user_id)
        else:
            try:
                token = upstream.get_token(upstream_id)
            except UpstreamError as exc:
                _reraise(exc)
            if token is not None:
                amount = real_units_to_api_usd(
                    int(token.get("remain_quota") or 0), key_rate(key.get("quota_rate"))
                )
                _record_balance(user_id, amount)
            else:
                amount = _balance(user_id)
        if amount <= 0:
            raise BillingError("empty")
        if frozen:
            # Баланс уже в promised (_ensure_pool считает frozen) — не удваиваем.
            _ensure_pool(Decimal(0), user_id)
        try:
            upstream.delete_key(upstream_id)
        except UpstreamError as exc:
            if "не найден" not in exc.message.lower() and "not found" not in exc.message.lower():
                _reraise(exc)
        _revoke_key(int(key["id"]))
        name = _key_name(user_id, telegram_id)
        rate = supplier_api_usd_rate()
        try:
            new_id, secret = upstream.create_child_key(name, amount, rate)
        except UpstreamError as exc:
            log.warning("перевыпуск не создал новый ключ, лимит сохранён у пользователя %s", user_id)
            raise BillingError("reissue-failed") from exc
        created_at = _store_key(user_id, name, secret, new_id, amount, rate)
        key = _active_key(user_id)
        stats = _key_stats(user_id, int(key["id"]), new_id, amount, rate) if key else {}
        return {
            "secret": secret,
            "base_url": _base_url(),
            "balance_usd": float(amount),
            "created_at": created_at.isoformat(),
            "frozen": False,
            **stats,
        }


def restore_key(user_id: int) -> dict:
    """Возобновляет доступ по замороженному ключу: квота снова у поставщика, secret тот же."""
    with billing_lock:
        _require_not_blocked(user_id)
        _require_offer(user_id)
        key = _active_key(user_id)
        if key is None:
            raise BillingError("no-key")
        if key.get("frozen_at") is None:
            raise BillingError("not-frozen")
        amount = _balance(user_id)
        if amount <= 0:
            raise BillingError("empty")
        # Баланс frozen-ключа уже в promised — проверяем покрытие без удвоения.
        _ensure_pool(Decimal(0), user_id)
        rate = supplier_api_usd_rate()
        try:
            updated = upstream.update_quota(int(key["upstream_id"]), amount, rate)
        except UpstreamError as exc:
            _reraise(exc)
        _set_key_rate(int(key["id"]), rate)
        _clear_frozen(int(key["id"]))
        _set_key_quota(int(key["id"]), updated)
        with pool.connection() as conn:
            conn.execute("UPDATE users SET balance_usd = %s WHERE id = %s", (updated, user_id))
        stats = _key_stats(user_id, int(key["id"]), int(key["upstream_id"]), updated, rate)
        secret = str(key.get("secret") or "")
        return {
            "secret": secret,
            "prefix": key["prefix"],
            "base_url": _base_url(),
            "balance_usd": float(updated),
            "frozen": False,
            **stats,
        }


def freeze_idle_keys() -> int:
    """Замораживает ключи без запросов ≥ IDLE_FREEZE_DAYS: квота у поставщика → 0, баланс локально."""
    frozen_count = 0
    with billing_lock:
        with pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT k.id, k.user_id, k.upstream_id, k.quota_rate, u.balance_usd, u.telegram_id
                FROM api_keys k
                JOIN users u ON u.id = k.user_id
                WHERE k.revoked_at IS NULL
                  AND k.frozen_at IS NULL
                  AND k.upstream_id IS NOT NULL
                  AND u.balance_usd > 0
                  AND u.blocked_at IS NULL
                  AND COALESCE(
                      (SELECT MAX(us.created_at) FROM usage us WHERE us.user_id = k.user_id),
                      k.created_at
                  ) < NOW() - (%s * INTERVAL '1 day')
                """,
                (IDLE_FREEZE_DAYS,),
            ).fetchall()
        for row in rows:
            user_id = int(row["user_id"])
            key_id = int(row["id"])
            upstream_id = int(row["upstream_id"])
            rate = key_rate(row.get("quota_rate"))
            try:
                _sync_key(user_id, upstream_id, force=True)
                amount = _balance(user_id)
                if amount <= 0:
                    continue
                try:
                    upstream.update_quota(upstream_id, Decimal(0), rate)
                except UpstreamError as exc:
                    log.warning(
                        "не удалось обнулить квоту ключа %s user=%s: %s",
                        upstream_id,
                        user_id,
                        exc.message,
                    )
                    continue
                try:
                    with pool.connection() as conn:
                        marked = conn.execute(
                            """
                            UPDATE api_keys
                            SET frozen_at = NOW(), quota_usd = 0
                            WHERE id = %s AND revoked_at IS NULL AND frozen_at IS NULL
                            RETURNING id
                            """,
                            (key_id,),
                        ).fetchone()
                        if marked is None:
                            # Уже заморожен/отозван — вернём квоту на ключ.
                            upstream.update_quota(upstream_id, amount, rate)
                            continue
                        # Локальный баланс сохраняем — sync больше не трогает frozen.
                        conn.execute(
                            "UPDATE users SET balance_usd = %s WHERE id = %s",
                            (amount, user_id),
                        )
                except Exception:
                    # Квота уже 0 у поставщика — откатываем, чтобы sync не обнулил balance.
                    try:
                        upstream.update_quota(upstream_id, amount, rate)
                    except UpstreamError:
                        log.exception(
                            "не удалось откатить квоту после сбоя заморозки user=%s key=%s",
                            user_id,
                            upstream_id,
                        )
                    raise
                frozen_count += 1
                notify_key_frozen_async(int(row["telegram_id"] or 0), amount, IDLE_FREEZE_DAYS)
                log.info(
                    "ключ user=%s заморожен (простой ≥%s дн.), освобождено %.4f USD у поставщика",
                    user_id,
                    IDLE_FREEZE_DAYS,
                    amount,
                )
            except Exception:
                log.exception("не удалось заморозить ключ user=%s", user_id)
    return frozen_count


def _key_name(user_id: int, telegram_id: int | None) -> str:
    # Пользователи с сайта без Telegram — метим по внутреннему id.
    label = str(telegram_id) if telegram_id else f"web{user_id}"
    return f"aimarket-{label}-{secrets.token_hex(3)}"


def describe_key(user_id: int) -> dict:
    with billing_lock:
        _require_not_blocked(user_id)
        key = _active_key(user_id)
        if key is None:
            raise BillingError("no-key")
        secret = str(key["secret"] or "")
        if not secret:
            try:
                secret = upstream.reveal_key(int(key["upstream_id"]))
            except UpstreamError as exc:
                _reraise(exc)
            with pool.connection() as conn:
                conn.execute("UPDATE api_keys SET secret = %s WHERE id = %s", (secret, key["id"]))
        created_at = key["created_at"]
        frozen_at = key.get("frozen_at")
        upstream_id = int(key["upstream_id"]) if key["upstream_id"] else None
        with pool.connection() as conn:
            quota_row = conn.execute(
                "SELECT quota_usd FROM api_keys WHERE id = %s",
                (key["id"],),
            ).fetchone()
        quota = Decimal(quota_row["quota_usd"] or 0) if quota_row else Decimal(0)
        stats = _key_stats(
            user_id, int(key["id"]), upstream_id, quota, key_rate(key.get("quota_rate"))
        )
        return {
            "secret": secret,
            "prefix": key["prefix"],
            "base_url": _base_url(),
            "balance_usd": float(_balance(user_id)),
            "created_at": created_at.isoformat() if created_at is not None else "",
            "frozen": frozen_at is not None,
            "frozen_at": iso_utc(frozen_at) if frozen_at is not None else "",
            **stats,
        }


def _sync_key(user_id: int, upstream_id: int, *, force: bool = False) -> None:
    try:
        token = upstream.get_token(upstream_id)
    except UpstreamError as exc:
        log.warning("не удалось сверить ключ %s: %s", upstream_id, exc.message)
        return
    if token is None:
        with pool.connection() as conn:
            conn.execute(
                "UPDATE api_keys SET revoked_at = NOW() WHERE upstream_id = %s AND revoked_at IS NULL",
                (upstream_id,),
            )
        return
    if not bool(token.get("limit_by_wallet_charge")):
        try:
            if upstream.ensure_limit_by_wallet_charge(upstream_id, token):
                token = upstream.get_token(upstream_id) or token
                log.info("ключ %s: включён limit_by_wallet_charge", upstream_id)
        except UpstreamError as exc:
            log.warning(
                "не удалось включить limit_by_wallet_charge для ключа %s: %s",
                upstream_id,
                exc.message,
            )
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT u.balance_usd, k.id, k.name, k.secret, k.quota_rate
            FROM users u
            JOIN api_keys k ON k.user_id = u.id AND k.revoked_at IS NULL
            WHERE u.id = %s AND k.upstream_id = %s
            """,
            (user_id, upstream_id),
        ).fetchone()
    # remain_quota у поставщика — реальные $; клиенту — API-$ по курсу ключа.
    rate = key_rate((row or {}).get("quota_rate"))
    amount = real_units_to_api_usd(int(token.get("remain_quota") or 0), rate)
    key_id = int(row["id"]) if row else None
    token_name = str((row or {}).get("name") or token.get("name") or "")
    token_secret = str((row or {}).get("secret") or "")
    if not token_secret and key_id is not None:
        try:
            token_secret = upstream.reveal_key(upstream_id)
            with pool.connection() as conn:
                conn.execute("UPDATE api_keys SET secret = %s WHERE id = %s", (token_secret, key_id))
        except UpstreamError as exc:
            log.warning("не удалось получить секрет ключа %s: %s", upstream_id, exc.message)
    spent, new_usages = _import_usage(
        user_id,
        key_id,
        upstream_id,
        token_name,
        rate,
        token_secret=token_secret,
        force=force,
    )
    _dedupe_usage_logs(user_id)
    if key_id is not None:
        with pool.connection() as conn:
            _attach_usage_to_key(user_id, key_id, conn)
    # Падение лимита без записи в журнале router.cheap — это правка квоты, не запрос.
    with pool.connection() as conn:
        conn.execute(
            "DELETE FROM usage WHERE user_id = %s AND upstream_log_id IS NULL",
            (user_id,),
        )
    # Ключ обнулён у поставщика, а у клиента остался баланс, не объяснённый расходом, —
    # считаем его замороженным (как после простоя): баланс сохраняем, клиент может восстановить ключ.
    frozen_now = False
    if amount <= 0 and key_id is not None:
        current = _balance(user_id)
        consumed = min(max(spent or Decimal(0), Decimal(0)), current)
        leftover = (current - consumed).quantize(Decimal("0.0001"))
        if leftover > 0:
            _record_balance(user_id, leftover, consumed)
            with pool.connection() as conn:
                marked = conn.execute(
                    """
                    UPDATE api_keys SET frozen_at = NOW(), quota_usd = 0
                    WHERE id = %s AND revoked_at IS NULL AND frozen_at IS NULL
                    RETURNING id
                    """,
                    (key_id,),
                ).fetchone()
                tg_row = conn.execute(
                    "SELECT telegram_id FROM users WHERE id = %s AND blocked_at IS NULL",
                    (user_id,),
                ).fetchone()
            if marked is not None and tg_row is not None:
                notify_key_frozen_async(int(tg_row["telegram_id"] or 0), leftover, IDLE_FREEZE_DAYS)
            frozen_now = True
            log.info(
                "ключ user=%s обнулён у поставщика при балансе %.4f USD — помечен замороженным",
                user_id,
                leftover,
            )
    if not frozen_now:
        _record_balance(user_id, amount, spent)
    _warn_if_usage_differs(user_id, token)
    with pool.connection() as conn:
        conn.execute(
            """
            UPDATE api_keys
            SET quota_usd = %s
            WHERE upstream_id = %s AND revoked_at IS NULL
            """,
            (amount, upstream_id),
        )
    with pool.connection() as conn:
        user_row = conn.execute(
            "SELECT telegram_id FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    telegram_id = int(user_row["telegram_id"] or 0) if user_row else 0
    key_label = token_name
    if key_id is not None:
        with pool.connection() as conn:
            key_row = conn.execute(
                "SELECT prefix, secret, quota_usd FROM api_keys WHERE id = %s",
                (key_id,),
            ).fetchone()
        if key_row is not None:
            secret = str(key_row.get("secret") or "")
            prefix = str(key_row.get("prefix") or "")
            if len(secret) > 12:
                key_label = f"{secret[:8]}...{secret[-4:]}"
            elif prefix:
                key_label = prefix
            limit_usd = _key_spent_api_usd(key_id) + amount
        else:
            limit_usd = amount
    else:
        limit_usd = amount
    from app.notifications import process_balance_alerts, process_new_usages

    with pool.connection() as conn:
        balance_row = conn.execute(
            "SELECT balance_usd FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    user_balance = Decimal(balance_row["balance_usd"]) if balance_row else amount
    process_new_usages(user_id, telegram_id, key_id, new_usages, user_balance)
    if not frozen_now:
        process_balance_alerts(
            user_id,
            telegram_id,
            key_id,
            amount,
            limit_usd,
            key_label=key_label,
        )
    if _is_blocked(user_id):
        try:
            status = int(token.get("status") or 1)
        except (TypeError, ValueError):
            status = 1
        if status != 2:
            try:
                upstream.disable_key(upstream_id)
            except UpstreamError as exc:
                log.warning(
                    "не удалось отключить ключ %s у заблокированного пользователя %s: %s",
                    upstream_id,
                    user_id,
                    exc.message,
                )


def _ensure_pool(extra: Decimal, user_id: int) -> None:
    # Раньше сверяли сумму зачисления с балансом кабинета router.cheap и
    # блокировали оплату статусом awaiting_supplier. Проверку убрали: лимит
    # выставляем у поставщика без предпроверки. Аргументы оставлены — вызовы те же.
    return


def _require_offer(user_id: int) -> None:
    with pool.connection() as conn:
        row = conn.execute("SELECT offer_accepted_at FROM users WHERE id = %s", (user_id,)).fetchone()
    if row is None or row["offer_accepted_at"] is None:
        raise BillingError("offer")


def _require_not_blocked(user_id: int) -> None:
    if _is_blocked(user_id):
        raise BillingError("blocked")


def _is_blocked(user_id: int) -> bool:
    with pool.connection() as conn:
        row = conn.execute("SELECT blocked_at FROM users WHERE id = %s", (user_id,)).fetchone()
    return row is not None and row["blocked_at"] is not None


def _user_exists(user_id: int) -> bool:
    with pool.connection() as conn:
        row = conn.execute("SELECT id FROM users WHERE id = %s", (user_id,)).fetchone()
    return row is not None


def _active_key(user_id: int) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(
            """
            SELECT id, upstream_id, prefix, secret, created_at, frozen_at, quota_rate
            FROM api_keys
            WHERE user_id = %s AND revoked_at IS NULL AND upstream_id IS NOT NULL
            """,
            (user_id,),
        ).fetchone()


def _clear_frozen(key_id: int) -> None:
    with pool.connection() as conn:
        conn.execute(
            "UPDATE api_keys SET frozen_at = NULL WHERE id = %s",
            (key_id,),
        )


def _balance(user_id: int) -> Decimal:
    with pool.connection() as conn:
        row = conn.execute("SELECT balance_usd FROM users WHERE id = %s", (user_id,)).fetchone()
    if row is None:
        raise BillingError("balance")
    return Decimal(row["balance_usd"])


def _record_balance(user_id: int, amount: Decimal, spent: Decimal | None = None) -> None:
    """Сверяет локальный баланс с остатком ключа.

    Уменьшение, подтверждённое новыми строками журнала, — расход.
    Остальная разница — ручное изменение лимита, оно не увеличивает расход.
    """
    current = _balance(user_id)
    delta = (current - amount).quantize(Decimal("0.0001"))
    if spent is None:
        consumed = delta if delta > 0 else Decimal(0)
    else:
        consumed = min(max(spent, Decimal(0)), delta) if delta > 0 else Decimal(0)
        consumed = consumed.quantize(Decimal("0.0001"))
    adjustment = (consumed - delta).quantize(Decimal("0.0001"))
    with pool.connection() as conn:
        conn.execute("UPDATE users SET balance_usd = %s WHERE id = %s", (amount, user_id))
        if consumed > 0:
            conn.execute(
                """
                INSERT INTO ledger (user_id, amount_kopecks, kind, note, amount_usd)
                VALUES (%s, 0, 'spend', 'расход', %s)
                """,
                (user_id, consumed),
            )
        if adjustment != 0:
            conn.execute(
                """
                INSERT INTO ledger (user_id, amount_kopecks, kind, note, amount_usd)
                VALUES (%s, 0, 'adjust', 'изменение лимита', %s)
                """,
                (user_id, adjustment),
            )
    if consumed > 0:
        from app.payment_buckets import apply_spend

        apply_spend(user_id, consumed)


def _set_balance(
    user_id: int,
    amount: Decimal,
    kind: str,
    note: str,
    amount_kopecks: int,
    delta_usd: Decimal,
    write_ledger: bool = True,
) -> None:
    with pool.connection() as conn:
        conn.execute("UPDATE users SET balance_usd = %s WHERE id = %s", (amount, user_id))
        if write_ledger and kind:
            conn.execute(
                """
                INSERT INTO ledger (user_id, amount_kopecks, kind, note, amount_usd)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (user_id, amount_kopecks, kind, note, delta_usd),
            )


def _set_key_quota(key_id: int, amount: Decimal) -> None:
    with pool.connection() as conn:
        conn.execute("UPDATE api_keys SET quota_usd = %s WHERE id = %s", (amount, key_id))


def _key_spent_api_usd(key_id: int) -> Decimal:
    """Расход ключа в API-$ по журналу usage (уже по курсу, действовавшему на момент запроса)."""
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(quota_units), 0) AS units FROM usage WHERE api_key_id = %s",
            (key_id,),
        ).fetchone()
    return units_to_usd(int(row["units"] or 0))


def _set_key_rate(key_id: int, rate: Decimal) -> None:
    with pool.connection() as conn:
        conn.execute("UPDATE api_keys SET quota_rate = %s WHERE id = %s", (rate, key_id))


def _revoke_key(key_id: int) -> None:
    with pool.connection() as conn:
        conn.execute("UPDATE api_keys SET revoked_at = NOW() WHERE id = %s", (key_id,))


def _store_key(
    user_id: int,
    name: str,
    secret: str,
    upstream_id: int,
    amount: Decimal,
    rate: Decimal,
) -> datetime:
    prefix = secret[:12]
    digest = hashlib.sha256(secret.encode()).hexdigest()
    try:
        with pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO api_keys (
                    user_id, name, prefix, secret_hash, secret, upstream_id, quota_usd, quota_rate
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING created_at
                """,
                (user_id, name, prefix, digest, secret, upstream_id, amount, rate),
            ).fetchone()
        return row["created_at"]
    except Exception:
        try:
            upstream.delete_key(upstream_id)
        except UpstreamError:
            log.warning("ключ router.cheap %s остался после ошибки записи", upstream_id)
        raise


def _attach_usage_to_key(user_id: int, key_id: int, conn) -> None:
    conn.execute(
        """
        UPDATE usage
        SET api_key_id = %s
        WHERE user_id = %s AND api_key_id IS NULL
        """,
        (key_id, user_id),
    )


def _key_stats(
    user_id: int,
    key_id: int,
    upstream_id: int | None,
    quota_usd: Decimal,
    rate: Decimal,
) -> dict:
    remain = quota_usd
    used = Decimal(0)
    if upstream_id:
        try:
            token = upstream.get_token(upstream_id)
            if token:
                remain = real_units_to_api_usd(int(token.get("remain_quota") or 0), rate)
                used = real_units_to_api_usd(int(token.get("used_quota") or 0), rate)
        except UpstreamError:
            pass
    with pool.connection() as conn:
        stats = usage_period_stats(conn, user_id)
    spent_logs = units_to_usd(int(stats["spent_units"]))
    # used_quota у поставщика копит реальные $ за всю жизнь ключа, в т.ч. по старому курсу,
    # поэтому × текущий курс его завышает. Журнал usage уже в API-$ — он главный.
    if spent_logs > 0:
        used = spent_logs
    limit = (remain + used).quantize(Decimal("0.01"))
    last = stats["last_request_at"]
    return {
        "quota_usd": float(remain),
        "spent_usd": float(used),
        "limit_usd": float(limit),
        "prompt_tokens": stats["prompt_tokens"],
        "completion_tokens": stats["completion_tokens"],
        "last_request_at": iso_utc(last),
        "spent_today_usd": stats["spent_today_usd"],
        "spent_month_usd": stats["spent_month_usd"],
        "spent_week_usd": stats["spent_week_usd"],
        "spent_today_date": stats["spent_today_date"],
    }


def _base_url() -> str:
    return upstream_base()


def upstream_base() -> str:
    from app.config import settings

    return settings.router_base_url.rstrip("/") + "/v1"


def _import_usage(
    user_id: int,
    key_id: int | None,
    upstream_id: int,
    token_name: str,
    rate: Decimal,
    *,
    token_secret: str = "",
    force: bool = False,
) -> tuple[Decimal, list[dict]]:
    if key_id is None:
        return Decimal(0), []
    if not token_secret.strip() and not (token_name and upstream._has_root_key()):
        log.warning(
            "импорт расходов user=%s: нет секрета ключа и root не задан в админке",
            user_id,
        )
        return Decimal(0), []
    _cleanup_legacy_display_usage(user_id)
    inserted_units = 0
    new_usages: list[dict] = []
    page = 1
    fetched_rows = 0
    refreshed_rows = 0
    try:
        while page <= 20:
            items, complete = upstream.spend_logs(
                token_secret,
                token_name=token_name,
                upstream_id=upstream_id,
                page=page,
                force=force,
            )
            if items:
                fetched_rows += len(items)
                page_units, page_usages, page_refreshed = _save_usage_page(
                    user_id, key_id, items, rate
                )
                inserted_units += page_units
                refreshed_rows += page_refreshed
                new_usages.extend(page_usages)
            if complete:
                break
            page += 1
        if inserted_units:
            log.info(
                "импортировано новых расходов на %s units для ключа %s (user=%s)",
                inserted_units,
                token_name or key_id,
                user_id,
            )
        elif page == 1 and fetched_rows:
            log.info(
                "расходы синхронизированы для user=%s (ключ %s): %s строк, обновлено %s",
                user_id,
                token_name or key_id,
                fetched_rows,
                refreshed_rows,
            )
    except UpstreamError as exc:
        log.warning("журнал расходов router.cheap не прочитан: %s", exc.message)
    return units_to_usd(inserted_units), new_usages


def _should_notify_spend(created_at: datetime) -> bool:
    moment = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - moment.astimezone(timezone.utc)).total_seconds()
    return age <= _NOTIFY_MAX_AGE_SEC


def _usage_notice(
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    units: int,
) -> dict:
    return {
        "model_name": model_name,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "amount_usd": float(units_to_usd(units)),
    }


def _track_new_usage(
    new_usages: list[dict],
    *,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    units: int,
    created_at: datetime,
) -> None:
    if units <= 0:
        return
    if _should_notify_spend(created_at):
        new_usages.append(
            _usage_notice(model_name, prompt_tokens, completion_tokens, units)
        )


def _cleanup_legacy_display_usage(user_id: int) -> None:
    """Удаляет строки с нестабильными display-id (1..N) из /api/log/token."""
    with pool.connection() as conn:
        removed = conn.execute(
            """
            DELETE FROM usage
            WHERE user_id = %s
              AND request_id = ''
              AND upstream_log_id IS NOT NULL
              AND upstream_log_id < 100000
            """,
            (user_id,),
        ).rowcount
    if removed:
        log.info("удалено %s устаревших строк расходов (display id) user=%s", removed, user_id)


def _dedupe_usage_logs(user_id: int) -> None:
    """Убирает дубли по request_id и legacy-строки без request_id."""
    with pool.connection() as conn:
        by_request = conn.execute(
            """
            DELETE FROM usage a
            USING usage b
            WHERE a.user_id = %s AND b.user_id = %s
              AND a.request_id <> '' AND a.request_id = b.request_id
              AND a.id < b.id
            """,
            (user_id, user_id),
        ).rowcount
        by_legacy = conn.execute(
            """
            DELETE FROM usage a
            USING usage b
            WHERE a.user_id = %s AND b.user_id = %s
              AND a.request_id = ''
              AND b.request_id <> ''
              AND date_trunc('second', a.created_at) = date_trunc('second', b.created_at)
              AND a.quota_units = b.quota_units
              AND a.model_name = b.model_name
              AND a.prompt_tokens = b.prompt_tokens
              AND a.completion_tokens = b.completion_tokens
            """,
            (user_id, user_id),
        ).rowcount
    removed = int(by_request or 0) + int(by_legacy or 0)
    if removed:
        log.info("удалено %s дублей расходов user=%s", removed, user_id)


def _patch_usage_row(
    conn,
    *,
    row_id: int,
    key_id: int,
    units: int,
    real_units: int,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    created_at: datetime,
    rate: Decimal | None = None,
) -> int:
    """Обновляет строку расхода. Возвращает итоговые quota_units (API-единицы).

    Курс уже посчитанной строки не меняем: пересчёт по текущему курсу задним числом
    разошёлся бы с уже списанным балансом. Но если поставщик уточнил само списание
    (закрыл pending, частичный возврат), пересчитываем сумму по курсу этой же строки.
    Строки старого кошелька 1:1 (quota_units = real_units) не трогаем.
    """
    prev = conn.execute(
        "SELECT quota_units, real_units FROM usage WHERE id = %s",
        (row_id,),
    ).fetchone()
    prev_units = int(prev["quota_units"] or 0) if prev else 0
    prev_real = int(prev["real_units"] or 0) if prev else 0
    if prev_units > 0:
        if real_units > 0 and prev_real > 0 and prev_units != prev_real and real_units != prev_real:
            row_rate = Decimal(prev_units) / Decimal(prev_real)
            # Отношение округлённых единиц чуть плавает — берём курс ключа, если это он.
            if rate is not None and rate > 0 and abs(row_rate - rate) <= rate / 100:
                row_rate = rate
            units = real_units_to_api_units(real_units, row_rate)
        else:
            units = 0
            real_units = 0
    conn.execute(
        """
        UPDATE usage
        SET api_key_id = %s,
            quota_units = CASE WHEN %s > 0 THEN %s ELSE quota_units END,
            real_units = CASE WHEN %s > 0 THEN %s ELSE real_units END,
            model_name = CASE WHEN %s <> '' THEN %s ELSE model_name END,
            prompt_tokens = CASE WHEN %s > 0 THEN %s ELSE prompt_tokens END,
            completion_tokens = CASE WHEN %s > 0 THEN %s ELSE completion_tokens END,
            created_at = %s
        WHERE id = %s
        """,
        (
            key_id,
            units,
            units,
            real_units,
            real_units,
            model_name,
            model_name,
            prompt_tokens,
            prompt_tokens,
            completion_tokens,
            completion_tokens,
            created_at,
            row_id,
        ),
    )
    return units if units > 0 else prev_units


def _save_usage_page(
    user_id: int, key_id: int, items: list[dict], rate: Decimal
) -> tuple[int, list[dict], int]:
    """Сохраняет журнал. В логе router.cheap — реальные $; в usage.quota_units — API-$ по курсу ключа."""
    parsed: list[dict] = []
    for item in items:
        row = parse_usage_log(item)
        if row is not None:
            parsed.append(row)
    if not parsed:
        return 0, [], 0

    inserted_units = 0
    refreshed_rows = 0
    new_usages: list[dict] = []
    with pool.connection() as conn:
        for row in parsed:
            log_id = int(row["upstream_log_id"])
            request_id = str(row.get("request_id") or "").strip()
            real_units = int(row["quota_units"])
            units = real_units_to_api_units(real_units, rate)
            model_name = str(row["model_name"])
            prompt_tokens = int(row["prompt_tokens"])
            completion_tokens = int(row["completion_tokens"])
            created_at = row["created_at"]

            prev = None
            if request_id:
                prev = conn.execute(
                    """
                    SELECT id, quota_units
                    FROM usage
                    WHERE user_id = %s AND request_id = %s
                    """,
                    (user_id, request_id),
                ).fetchone()
            if prev is None:
                prev = conn.execute(
                    """
                    SELECT id, quota_units
                    FROM usage
                    WHERE user_id = %s AND upstream_log_id = %s
                    """,
                    (user_id, log_id),
                ).fetchone()

            if prev is not None:
                prev_units = int(prev["quota_units"] or 0)
                effective = _patch_usage_row(
                    conn,
                    row_id=int(prev["id"]),
                    key_id=key_id,
                    units=units,
                    real_units=real_units,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    created_at=created_at,
                    rate=rate,
                )
                refreshed_rows += 1
                if request_id:
                    conn.execute(
                        "UPDATE usage SET request_id = %s, upstream_log_id = %s WHERE id = %s",
                        (request_id, log_id, int(prev["id"])),
                    )
                if prev_units == 0 and effective > 0:
                    inserted_units += effective
                    _track_new_usage(
                        new_usages,
                        model_name=model_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        units=effective,
                        created_at=created_at,
                    )
                continue

            if not _insert_usage(
                user_id,
                key_id,
                log_id,
                model_name,
                prompt_tokens,
                completion_tokens,
                units,
                created_at,
                conn,
                request_id=request_id,
                real_units=real_units,
            ):
                owner = conn.execute(
                    "SELECT user_id FROM usage WHERE upstream_log_id = %s",
                    (log_id,),
                ).fetchone()
                if owner is not None and int(owner["user_id"]) != user_id:
                    log.warning(
                        "расход upstream_log_id=%s уже у user=%s, пропуск user=%s",
                        log_id,
                        owner["user_id"],
                        user_id,
                    )
                    continue
                prev = conn.execute(
                    """
                    SELECT id, quota_units
                    FROM usage
                    WHERE user_id = %s AND upstream_log_id = %s
                    """,
                    (user_id, log_id),
                ).fetchone()
                if prev is None:
                    log.warning(
                        "расход upstream_log_id=%s не записан для user=%s",
                        log_id,
                        user_id,
                    )
                    continue
                prev_units = int(prev["quota_units"] or 0)
                effective = _patch_usage_row(
                    conn,
                    row_id=int(prev["id"]),
                    key_id=key_id,
                    units=units,
                    real_units=real_units,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    created_at=created_at,
                    rate=rate,
                )
                refreshed_rows += 1
                if request_id:
                    conn.execute(
                        "UPDATE usage SET request_id = %s, upstream_log_id = %s WHERE id = %s",
                        (request_id, log_id, int(prev["id"])),
                    )
                if prev_units == 0 and effective > 0:
                    inserted_units += effective
                    _track_new_usage(
                        new_usages,
                        model_name=model_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        units=effective,
                        created_at=created_at,
                    )
                continue

            if units > 0:
                inserted_units += units
                _track_new_usage(
                    new_usages,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    units=units,
                    created_at=created_at,
                )

    return inserted_units, new_usages, refreshed_rows


def _warn_if_usage_differs(user_id: int, token: dict) -> None:
    raw_used = token.get("used_quota")
    if raw_used in (None, ""):
        return
    try:
        official = int(raw_used)
    except (TypeError, ValueError):
        return
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(real_units), 0) AS units FROM usage WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    logged = int(row["units"] or 0)
    if logged != official:
        log.warning(
            "расход пользователя %s не совпал с router.cheap: журнал %s, used_quota %s",
            user_id,
            logged,
            official,
        )


def _insert_usage(
    user_id: int,
    key_id: int,
    upstream_log_id: int | None,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    quota_units: int,
    created_at: datetime,
    conn=None,
    *,
    request_id: str = "",
    real_units: int = 0,
) -> bool:
    sql = """
        INSERT INTO usage (
            user_id, api_key_id, upstream_log_id, request_id, model_name,
            prompt_tokens, completion_tokens, quota_units, real_units, created_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    if request_id:
        sql += (
            " ON CONFLICT (user_id, request_id) WHERE (request_id <> '')"
            " DO NOTHING RETURNING id"
        )
    elif upstream_log_id is not None:
        sql += (
            " ON CONFLICT (user_id, upstream_log_id) WHERE upstream_log_id IS NOT NULL"
            " DO NOTHING RETURNING id"
        )
    else:
        sql += " RETURNING id"
    params = (
        user_id,
        key_id,
        upstream_log_id,
        request_id[:64],
        model_name[:200],
        max(prompt_tokens, 0),
        max(completion_tokens, 0),
        quota_units,
        max(real_units, 0),
        created_at,
    )
    if conn is None:
        with pool.connection() as own:
            row = own.execute(sql, params).fetchone()
    else:
        row = conn.execute(sql, params).fetchone()
    return row is not None


def _reraise(exc: UpstreamError) -> None:
    text = exc.message.lower()
    if "не хватает" in text:
        raise BillingError("supplier") from exc
    if "не задан" in text:
        raise BillingError("supplier") from exc
    raise BillingError("upstream") from exc
