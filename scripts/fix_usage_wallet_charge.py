"""Пересчитать журнал usage по реальному списанию с кошелька router.cheap.

До исправления в usage.real_units писалось поле quota журнала router.cheap —
цена по прайсу модели («Claude $»), а с USD-кошелька списывается
other.wallet_quota_deducted (quota × курс типа модели: claude_max 25/112, gpt 1/50, …).
Из-за этого расход в аналитике, истории клиента и уведомлениях был завышен в 4–150 раз.
Балансы клиентов не затронуты: они берутся из остатка ключа у поставщика.

Строки после перехода на курс (quota_units <> real_units): пересчитываются обе суммы,
курс строки сохраняется.
Строки 1:1 с момента появления USD-кошелька (WALLET_SINCE): правится только real_units
(себестоимость), сумма клиента quota_units остаётся как была списана.
Строки старого кошелька «claude» (до WALLET_SINCE) не трогаем.

Запуск в контейнере backend (по умолчанию — только отчёт, без записи):
    docker exec -i -w /app aimarket-backend-1 python - < scripts/fix_usage_wallet_charge.py
    docker exec -i -w /app -e APPLY=1 aimarket-backend-1 python - < scripts/fix_usage_wallet_charge.py
"""
import os
import sys
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, "/app")

from app.db import pool
from app.money import real_units_to_api_units, units_to_usd
from app.upstream import log_wallet_units, upstream
from app.usage_logs import log_created_at

APPLY = os.environ.get("APPLY") == "1"
# Создание USD-кошелька («default») у router.cheap; до него списание шло 1:1 с кошелька «claude».
WALLET_SINCE = datetime(2026, 11, 10, 18, 0, tzinfo=timezone.utc)
PAGE_SIZE = 100
MAX_PAGES = 1000


def _usd(units: int) -> str:
    return f"${units_to_usd(int(units))}"


def _fetch_charges(since) -> dict[str, int]:
    """request_id → реальное списание (единицы) из журнала router.cheap, новые сначала."""
    charges: dict[str, int] = {}
    with upstream._lock:
        upstream._ensure_login()
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode({"p": str(page), "page_size": str(PAGE_SIZE), "type": "2"})
        with upstream._lock:
            payload = upstream._authed("GET", f"/api/log/self?{query}")
        data = payload.get("data") if isinstance(payload, dict) else None
        items = (data or {}).get("items") or []
        oldest = None
        for item in items:
            rid = str(item.get("request_id") or "").strip()[:64]
            if rid:
                charges.setdefault(rid, log_wallet_units(item))
            moment = log_created_at(item)
            if moment is not None and (oldest is None or moment < oldest):
                oldest = moment
        if page % 20 == 0:
            print(f"  страница {page}: {len(charges)} записей, до {oldest}", flush=True)
        if len(items) < PAGE_SIZE or (oldest is not None and oldest < since):
            break
        time.sleep(0.2)
    return charges


def main() -> None:
    pool.open()
    with pool.connection() as conn:
        bounds = conn.execute(
            """
            SELECT MIN(created_at) AS since, COUNT(*) AS n,
                   COALESCE(SUM(quota_units), 0) AS units, COALESCE(SUM(real_units), 0) AS real
            FROM usage
            WHERE real_units > 0 AND (quota_units <> real_units OR created_at >= %s)
            """,
            (WALLET_SINCE,),
        ).fetchone()
    if not bounds["n"]:
        print("Нет строк для пересчёта")
        return
    since = bounds["since"] - timedelta(days=1)
    print(
        f"Строк на USD-кошельке: {bounds['n']}, с {bounds['since']}; "
        f"сейчас {_usd(bounds['units'])} API / {_usd(bounds['real'])} real"
    )

    charges = _fetch_charges(since)
    print(f"Из журнала router.cheap прочитано {len(charges)} записей")

    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT g.id, g.request_id, g.quota_units, g.real_units, g.created_at, k.quota_rate
            FROM usage g
            LEFT JOIN api_keys k ON k.id = g.api_key_id
            WHERE g.real_units > 0 AND (g.quota_units <> g.real_units OR g.created_at >= %s)
            """,
            (WALLET_SINCE,),
        ).fetchall()

        updates: list[tuple[int, int, int]] = []
        missing = missing_units = 0
        zero = 0
        rated = legacy = 0
        before_units = after_units = before_real = after_real = 0
        by_day: dict = defaultdict(lambda: [0, 0, 0, 0])
        for row in rows:
            old_units = int(row["quota_units"])
            old_real = int(row["real_units"])
            new_real = charges.get(str(row["request_id"] or ""))
            if new_real is None:
                missing += 1
                missing_units += old_units
                continue
            if new_real <= 0:
                zero += 1
                continue
            if new_real == old_real:
                continue
            if old_units == old_real:
                # Эпоха 1:1: клиенту списано по прайсу модели, меняем только себестоимость.
                new_units = old_units
                legacy += 1
            else:
                row_rate = Decimal(old_units) / Decimal(old_real)
                key_rate = Decimal(row["quota_rate"] or 0)
                if key_rate > 0 and abs(row_rate - key_rate) <= key_rate / 100:
                    row_rate = key_rate
                new_units = real_units_to_api_units(new_real, row_rate)
                rated += 1
            updates.append((new_units, new_real, int(row["id"])))
            before_units += old_units
            after_units += new_units
            before_real += old_real
            after_real += new_real
            day = row["created_at"].date()
            stats = by_day[day]
            stats[0] += old_units
            stats[1] += new_units
            stats[2] += old_real
            stats[3] += new_real

        print(f"К пересчёту: {len(updates)} строк (по курсу {rated}, 1:1 только real {legacy})")
        print(f"  API: {_usd(before_units)} → {_usd(after_units)}")
        print(f"  real: {_usd(before_real)} → {_usd(after_real)}")
        print(f"Нет в журнале поставщика: {missing} строк ({_usd(missing_units)} API) — оставлены как есть")
        print(f"Списание 0 у поставщика: {zero} строк — оставлены как есть")
        for day in sorted(by_day):
            old, new, old_r, new_r = by_day[day]
            print(f"  {day}: API {_usd(old)} → {_usd(new)}, real {_usd(old_r)} → {_usd(new_r)}")

        if not APPLY:
            print("Только отчёт. Для записи запустите с APPLY=1")
            return
        with conn.transaction():
            for new_units, new_real, row_id in updates:
                conn.execute(
                    "UPDATE usage SET quota_units = %s, real_units = %s WHERE id = %s",
                    (new_units, new_real, row_id),
                )
        print(f"Записано: {len(updates)} строк")


if __name__ == "__main__":
    main()
