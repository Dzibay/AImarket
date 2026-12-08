"""Разбор строк журнала router.cheap / New API."""

import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.upstream import _log_field, _log_quota_units, log_wallet_units

MSK = ZoneInfo("Europe/Moscow")


def _log_id_from_request_id(item: dict) -> int | None:
    raw = _log_field(item, "request_id", "RequestId")
    if raw in (None, ""):
        return None
    text = str(raw).strip()
    if not text:
        return None
    digest = hashlib.blake2b(text.encode(), digest_size=8).digest()
    value = int.from_bytes(digest, "big") & 0x7FFFFFFFFFFFFFFF
    return value if value > 0 else None


def _log_id_from_fingerprint(item: dict) -> int | None:
    created_at = log_created_at(item)
    if created_at is None:
        return None
    units = _log_quota_units(item)
    model = str(_log_field(item, "model_name", "model") or "")
    try:
        prompt = int(_log_field(item, "prompt_tokens") or 0)
    except (TypeError, ValueError):
        prompt = 0
    try:
        completion = int(_log_field(item, "completion_tokens") or 0)
    except (TypeError, ValueError):
        completion = 0
    stamp = int(created_at.timestamp())
    key = f"{stamp}|{model}|{units}|{prompt}|{completion}"
    digest = hashlib.blake2b(key.encode(), digest_size=8).digest()
    value = int.from_bytes(digest, "big") & 0x7FFFFFFFFFFFFFFF
    return value if value > 0 else None


def upstream_log_id(item: dict) -> int | None:
    from_request = _log_id_from_request_id(item)
    if from_request is not None:
        return from_request
    fingerprint = _log_id_from_fingerprint(item)
    if fingerprint is not None:
        return fingerprint
    raw = _log_field(item, "id", "Id")
    if raw in (None, ""):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    # /api/log/token подменяет id на 1..N — такие значения нестабильны.
    if value >= 100_000:
        return value
    return None


def log_created_at(item: dict) -> datetime | None:
    raw = _log_field(item, "created_at", "CreatedAt", "create_time")
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            number = None
        if number is not None and number > 0:
            raw = int(number)
        elif text.isdigit():
            raw = int(text)
        else:
            try:
                moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            if moment.tzinfo is None:
                # router.cheap иногда отдаёт локальное время без offset — считаем MSK
                moment = moment.replace(tzinfo=MSK)
            return moment.astimezone(timezone.utc)
    try:
        stamp = int(float(raw))
    except (TypeError, ValueError):
        return None
    if stamp > 10_000_000_000:
        stamp //= 1000
    if stamp <= 0:
        return None
    return datetime.fromtimestamp(stamp, timezone.utc)


def parse_usage_log(item: dict) -> dict | None:
    """Нормализованная строка расхода или None, если запись неполная."""
    log_id = upstream_log_id(item)
    created_at = log_created_at(item)
    if log_id is None or created_at is None:
        return None
    model_name = str(_log_field(item, "model_name", "model") or "")
    try:
        prompt_tokens = int(_log_field(item, "prompt_tokens") or 0)
    except (TypeError, ValueError):
        prompt_tokens = 0
    try:
        completion_tokens = int(_log_field(item, "completion_tokens") or 0)
    except (TypeError, ValueError):
        completion_tokens = 0
    # Реальное списание с кошелька, а не цена по прайсу модели (поле quota).
    units = log_wallet_units(item)
    if units <= 0 and not model_name:
        return None
    request_id = str(_log_field(item, "request_id", "RequestId") or "").strip()
    return {
        "upstream_log_id": log_id,
        "request_id": request_id[:64],
        "model_name": model_name[:200],
        "prompt_tokens": max(prompt_tokens, 0),
        "completion_tokens": max(completion_tokens, 0),
        "quota_units": units,
        "created_at": created_at,
    }
