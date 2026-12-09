"""Свой прокси-сервер для клиентов: домен сервиса вместо router.cheap.

Прокси — Caddy на отдельном VPS. Пропускает к router.cheap только API (/v1, /v1beta),
ключи остаются ключами router.cheap, учёт не меняется. На /health отвечает версией
конфига, по ней админка видит, что на сервере стоит актуальный Caddyfile.

Админка хранит в app_settings домен и SSH-доступ, генерирует ключ ed25519 и по SSH
ставит Caddy (proxy_assets/install.sh). Пароль от сервера, если его ввели, используется
один раз, чтобы прописать ключ, и нигде не сохраняется.
"""

from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import json
import logging
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from app.settings_store import (
    client_api_base,
    get_setting,
    proxy_domain,
    proxy_enabled,
    public_base_url,
    set_setting,
    upstream_root,
)

log = logging.getLogger("app.proxy")

_INSTALL_SCRIPT = Path(__file__).resolve().parent / "proxy_assets" / "install.sh"
_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_VERSION_MARK = "@@VERSION@@"
_DEPLOY_TIMEOUT_SEC = 20 * 60
_LOG_LIMIT = 400
_SSH_KEY_COMMENT = "aimarket-admin"


class ProxyError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        self.message = message or code
        super().__init__(self.message)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_json(key: str) -> dict:
    raw = get_setting(key)
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# ---------- Настройки ----------


def normalize_domain(raw: str) -> str:
    value = (raw or "").strip().lower()
    value = re.sub(r"^[a-z][a-z0-9+.-]*://", "", value)
    value = value.split("/", 1)[0].split(":", 1)[0].rstrip(".")
    if not value:
        return ""
    if not _HOST_RE.match(value):
        raise ProxyError("domain", "Домен указан неверно, нужен вид api.example.ru")
    return value


def normalize_ssh_host(raw: str) -> str:
    value = (raw or "").strip().lower()
    if not value:
        return ""
    try:
        return str(ipaddress.ip_address(value.strip("[]")))
    except ValueError:
        pass
    if not _HOST_RE.match(value):
        raise ProxyError("ssh_host", "Адрес сервера указан неверно")
    return value


def ssh_port() -> int:
    try:
        port = int(get_setting("proxy_ssh_port") or 22)
    except ValueError:
        return 22
    return port if 0 < port < 65536 else 22


def save_settings(domain: str, ssh_host: str, port: int, user: str) -> None:
    domain = normalize_domain(domain)
    host = normalize_ssh_host(ssh_host)
    user = (user or "").strip() or "root"
    if not _USER_RE.match(user):
        raise ProxyError("ssh_user", "Имя пользователя SSH указано неверно")
    if not 0 < int(port) < 65536:
        raise ProxyError("ssh_port", "Порт SSH должен быть от 1 до 65535")
    if domain != proxy_domain() and proxy_enabled():
        # Новый домен ещё не проверен: клиентам пока снова отдаём router.cheap.
        set_setting("proxy_enabled", "")
        _invalidate_client_caches()
    if host != get_setting("proxy_ssh_host") or str(port) != str(ssh_port()):
        set_setting("proxy_ssh_host_key", "")
    set_setting("proxy_domain", domain)
    set_setting("proxy_ssh_host", host)
    set_setting("proxy_ssh_port", str(int(port)))
    set_setting("proxy_ssh_user", user)


def set_enabled(enabled: bool) -> dict:
    if not enabled:
        set_setting("proxy_enabled", "")
        _invalidate_client_caches()
        return {}
    if not proxy_domain():
        raise ProxyError("no_domain", "Сначала укажите домен прокси")
    check = run_check()
    if not check.get("ok"):
        raise ProxyError("check_failed", "Прокси не прошёл проверку, клиентам он не выдан")
    set_setting("proxy_enabled", "1")
    _invalidate_client_caches()
    return check


def _invalidate_client_caches() -> None:
    from app.api.web import invalidate_config_cache

    invalidate_config_cache()


# ---------- Caddyfile ----------


def _render(domain: str) -> str:
    upstream = upstream_root()
    upstream_host = urlparse(upstream).hostname or "router.cheap"
    site = public_base_url()
    fallback = f"redir {site}{{uri}} 302" if site else "respond 404"
    return f"""# Сгенерировано админкой aimarket. Ручные правки перезапишутся при следующем развёртывании.
{domain} {{
\t@api path /v1 /v1/* /v1beta /v1beta/*
\thandle @api {{
\t\treverse_proxy {upstream} {{
\t\t\theader_up Host {upstream_host}
\t\t\tflush_interval -1
\t\t\ttransport http {{
\t\t\t\tdial_timeout 15s
\t\t\t}}
\t\t}}
\t}}
\thandle /health {{
\t\theader Cache-Control no-store
\t\trespond "aimarket-proxy {_VERSION_MARK}" 200
\t}}
\thandle {{
\t\t{fallback}
\t}}
}}
"""


def caddyfile(domain: str | None = None) -> tuple[str, str]:
    """(текст Caddyfile, версия). Версия — хэш конфига, её отдаёт /health."""
    domain = domain if domain is not None else proxy_domain()
    if not domain:
        return "", ""
    template = _render(domain)
    version = hashlib.sha256(template.encode("utf-8")).hexdigest()[:12]
    return template.replace(_VERSION_MARK, version), version


# ---------- SSH ----------


def generate_ssh_key() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    private = ed25519.Ed25519PrivateKey.generate()
    private_text = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH,
        serialization.NoEncryption(),
    ).decode("ascii")
    public_text = private.public_key().public_bytes(
        serialization.Encoding.OpenSSH,
        serialization.PublicFormat.OpenSSH,
    ).decode("ascii")
    public_text = f"{public_text} {_SSH_KEY_COMMENT}"
    set_setting("proxy_ssh_private_key", private_text)
    set_setting("proxy_ssh_public_key", public_text)
    return public_text


def _fingerprint(key_line: str) -> str:
    parts = key_line.split()
    if len(parts) < 2:
        return ""
    try:
        blob = base64.b64decode(parts[1])
    except ValueError:
        return ""
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")
    return f"{parts[0]} SHA256:{digest}"


def _connect(password: str = ""):
    import paramiko

    host = get_setting("proxy_ssh_host")
    user = get_setting("proxy_ssh_user") or "root"
    private_text = get_setting("proxy_ssh_private_key")
    if not host:
        raise ProxyError("no_ssh_host", "Не указан адрес сервера")
    if not private_text:
        raise ProxyError("no_ssh_key", "Сначала создайте SSH-ключ")
    pkey = paramiko.Ed25519Key.from_private_key(io.StringIO(private_text))
    pinned = get_setting("proxy_ssh_host_key")
    seen: dict[str, str] = {}

    class _Pinned(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):  # noqa: ANN001
            current = f"{key.get_name()} {key.get_base64()}"
            if pinned and pinned != current:
                raise ProxyError(
                    "host_key_changed",
                    "Ключ сервера изменился с прошлого подключения. Если сервер переустановили, "
                    "сохраните настройки заново: ключ сервера сбросится.",
                )
            seen["key"] = current

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(_Pinned())
    try:
        client.connect(
            host,
            port=ssh_port(),
            username=user,
            pkey=pkey,
            password=password or None,
            timeout=15,
            banner_timeout=20,
            auth_timeout=20,
            look_for_keys=False,
            allow_agent=False,
        )
    except ProxyError:
        client.close()
        raise
    except paramiko.AuthenticationException as exc:
        client.close()
        hint = "проверьте пароль" if password else "добавьте публичный ключ в authorized_keys или введите пароль"
        raise ProxyError("ssh_auth", f"Сервер не пустил по SSH: {hint}") from exc
    except (OSError, paramiko.SSHException) as exc:
        client.close()
        raise ProxyError("ssh_connect", f"Не удалось подключиться по SSH: {exc}") from exc
    if not pinned and seen.get("key"):
        set_setting("proxy_ssh_host_key", seen["key"])
    return client


def _run(client, command: str, stdin_text: str, on_line, timeout: int) -> int:
    channel = client.get_transport().open_session()
    channel.set_combine_stderr(True)
    channel.settimeout(timeout)
    channel.exec_command(command)
    if stdin_text:
        channel.sendall(stdin_text.encode("utf-8"))
    channel.shutdown_write()
    pending = b""
    deadline = time.monotonic() + timeout
    try:
        while True:
            if time.monotonic() > deadline:
                raise ProxyError("timeout", "Сервер не ответил вовремя")
            chunk = channel.recv(4096)
            if not chunk:
                break
            pending += chunk
            *lines, pending = re.split(rb"\r\n|\n|\r", pending)
            for line in lines:
                on_line(line.decode("utf-8", errors="replace"))
    except socket.timeout as exc:
        raise ProxyError("timeout", "Сервер долго молчит, развёртывание прервано") from exc
    if pending:
        on_line(pending.decode("utf-8", errors="replace"))
    return channel.recv_exit_status()


# ---------- Развёртывание ----------

_deploy_lock = threading.Lock()
_deploy_state: dict | None = None


def deploy_state() -> dict:
    with _deploy_lock:
        if _deploy_state is not None:
            return dict(_deploy_state, log=list(_deploy_state["log"]))
    state = _load_json("proxy_deploy")
    if state.get("status") == "running":
        # Бэкенд перезапустился посреди развёртывания.
        state["status"] = "error"
        state["error"] = "Развёртывание прервано перезапуском бэкенда"
    state.setdefault("status", "idle")
    state.setdefault("log", [])
    return state


def _persist_deploy() -> None:
    with _deploy_lock:
        if _deploy_state is None:
            return
        snapshot = dict(_deploy_state, log=_deploy_state["log"][-_LOG_LIMIT:])
    set_setting("proxy_deploy", json.dumps(snapshot, ensure_ascii=False))


def start_deploy(password: str = "") -> dict:
    global _deploy_state
    domain = proxy_domain()
    if not domain:
        raise ProxyError("no_domain", "Сначала укажите домен прокси")
    if not get_setting("proxy_ssh_host"):
        raise ProxyError("no_ssh_host", "Не указан адрес сервера")
    if not get_setting("proxy_ssh_private_key"):
        raise ProxyError("no_ssh_key", "Сначала создайте SSH-ключ")
    text, version = caddyfile(domain)
    with _deploy_lock:
        if _deploy_state is not None and _deploy_state["status"] == "running":
            raise ProxyError("deploy_running", "Развёртывание уже идёт")
        _deploy_state = {
            "status": "running",
            "started_at": _now_iso(),
            "finished_at": "",
            "domain": domain,
            "version": version,
            "error": "",
            "log": [],
        }
    _persist_deploy()
    threading.Thread(
        target=_deploy_worker,
        args=(text, password),
        name="proxy-deploy",
        daemon=True,
    ).start()
    return deploy_state()


def _log_line(line: str) -> None:
    clean = _ANSI_RE.sub("", line).rstrip()
    if not clean:
        return
    with _deploy_lock:
        if _deploy_state is None:
            return
        _deploy_state["log"].append(clean[:500])
        if len(_deploy_state["log"]) > _LOG_LIMIT:
            del _deploy_state["log"][: len(_deploy_state["log"]) - _LOG_LIMIT]


def _finish(status: str, error: str = "") -> None:
    with _deploy_lock:
        if _deploy_state is None:
            return
        _deploy_state["status"] = status
        _deploy_state["error"] = error
        _deploy_state["finished_at"] = _now_iso()
    _persist_deploy()


def _deploy_worker(caddy_text: str, password: str) -> None:
    client = None
    try:
        host = get_setting("proxy_ssh_host")
        user = get_setting("proxy_ssh_user") or "root"
        _log_line(f"Подключаюсь к {user}@{host}:{ssh_port()}")
        client = _connect(password)
        _log_line("SSH: подключено, " + _fingerprint(get_setting("proxy_ssh_host_key")))
        if password:
            public = get_setting("proxy_ssh_public_key").strip()
            add_key = (
                "umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && "
                f"(grep -qxF '{public}' ~/.ssh/authorized_keys || echo '{public}' >> ~/.ssh/authorized_keys)"
            )
            code = _run(client, add_key, "", _log_line, 60)
            if code != 0:
                raise ProxyError("ssh_key_install", "Не удалось прописать SSH-ключ на сервере")
            _log_line("SSH-ключ админки добавлен в authorized_keys, пароль больше не нужен")
        script = _INSTALL_SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n")
        payload = base64.b64encode(caddy_text.encode("utf-8")).decode("ascii")
        stdin_text = f"export CADDYFILE_B64='{payload}'\n{script}"
        command = "bash -s" if user == "root" else "sudo -n bash -s"
        code = _run(client, command, stdin_text, _log_line, _DEPLOY_TIMEOUT_SEC)
        if code != 0:
            hint = " (для пользователя не root нужен sudo без пароля)" if user != "root" else ""
            raise ProxyError("install_failed", f"Установка завершилась с кодом {code}{hint}")
        _log_line("Проверяю прокси снаружи")
        check = run_check()
        # Первый сертификат Caddy выпускает несколько секунд после запуска.
        for _ in range(6):
            if check.get("ok"):
                break
            _log_line("Прокси ещё не готов (часто ждёт сертификат), повторю через 10 с")
            time.sleep(10)
            check = run_check()
        if check.get("ok"):
            _log_line("Проверка пройдена")
        else:
            _log_line("Проверка не пройдена: " + "; ".join(
                item["text"] for item in check.get("items", []) if item.get("tone") == "bad"
            ))
        _finish("ok")
    except ProxyError as exc:
        _log_line("ОШИБКА: " + exc.message)
        _finish("error", exc.message)
    except Exception as exc:  # noqa: BLE001
        log.exception("развёртывание прокси")
        _log_line(f"ОШИБКА: {exc}")
        _finish("error", str(exc))
    finally:
        if client is not None:
            client.close()


# ---------- Проверка ----------


def _probe(url: str, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "aimarket-proxy-check"})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read(2000)
    except urllib.error.HTTPError as exc:
        status = exc.code
        body = exc.read(2000) if exc.fp else b""
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            return {"error": "сертификат не прошёл проверку (Caddy ещё не выпустил его или DNS указывает не туда)"}
        if isinstance(reason, ssl.SSLError):
            return {"error": f"ошибка TLS: {reason}"}
        return {"error": str(reason)}
    except (TimeoutError, socket.timeout):
        return {"error": "нет ответа за %d с" % timeout}
    except OSError as exc:
        return {"error": str(exc)}
    return {
        "status": status,
        "ms": int((time.monotonic() - started) * 1000),
        "body": body.decode("utf-8", errors="replace")[:300],
    }


def _resolve(domain: str) -> list[str]:
    infos = socket.getaddrinfo(domain, 443, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def run_check() -> dict:
    domain = proxy_domain()
    items: list[dict] = []

    def add(item_id: str, label: str, tone: str, text: str) -> None:
        items.append({"id": item_id, "label": label, "tone": tone, "text": text})

    if not domain:
        add("domain", "Домен", "bad", "Домен прокси не указан")
        return _store_check(items)

    root = f"https://{domain}"
    try:
        addresses = _resolve(domain)
    except OSError as exc:
        add("dns", "DNS", "bad", f"Домен не резолвится: {exc}")
        return _store_check(items)
    ssh_host = get_setting("proxy_ssh_host")
    server_ips: list[str] = []
    if ssh_host:
        try:
            server_ips = _resolve(ssh_host)
        except OSError:
            server_ips = []
    if server_ips and not set(server_ips) & set(addresses):
        add("dns", "DNS", "warn", f"{domain} → {', '.join(addresses)}, а сервер — {', '.join(server_ips)}")
    else:
        add("dns", "DNS", "ok", f"{domain} → {', '.join(addresses)}")

    health = _probe(f"{root}/health", timeout=10)
    _, version = caddyfile(domain)
    if "error" in health:
        add("health", "Прокси", "bad", health["error"])
        return _store_check(items)
    body = health.get("body", "").strip()
    if health["status"] != 200 or not body.startswith("aimarket-proxy"):
        add("health", "Прокси", "bad", f"/health ответил {health['status']}: это не прокси aimarket")
        return _store_check(items)
    deployed = body.removeprefix("aimarket-proxy").strip()
    if deployed != version:
        add("health", "Прокси", "warn", f"Работает, но конфиг устарел ({deployed or '—'} вместо {version}): разверните заново")
    else:
        add("health", "Прокси", "ok", f"Работает, конфиг {version}, HTTPS в порядке, {health['ms']} мс")

    via_proxy = _probe(f"{root}/v1/models", timeout=20)
    direct = _probe(f"{upstream_root()}/v1/models", timeout=20)
    if "error" in via_proxy:
        add("api", "API через прокси", "bad", via_proxy["error"])
    elif via_proxy["status"] >= 500:
        add("api", "API через прокси", "bad", f"Ответ {via_proxy['status']}: прокси не достучался до router.cheap")
    elif "error" not in direct and direct["status"] != via_proxy["status"]:
        add(
            "api",
            "API через прокси",
            "warn",
            f"Ответ {via_proxy['status']}, а напрямую {direct['status']}",
        )
    else:
        add("api", "API через прокси", "ok", f"Ответ {via_proxy['status']} как у router.cheap, {via_proxy['ms']} мс")
    if "error" in direct:
        add("direct", "router.cheap напрямую", "warn", direct["error"])
    else:
        add("direct", "router.cheap напрямую", "ok", f"Ответ {direct['status']}, {direct['ms']} мс (из бэкенда)")
    return _store_check(items)


def _store_check(items: list[dict]) -> dict:
    result = {
        "ok": bool(items) and not any(item["tone"] == "bad" for item in items),
        "checked_at": _now_iso(),
        "domain": proxy_domain(),
        "items": items,
    }
    set_setting("proxy_check", json.dumps(result, ensure_ascii=False))
    return result


# ---------- Состояние для админки ----------


def admin_state() -> dict:
    domain = proxy_domain()
    text, version = caddyfile(domain)
    host_key = get_setting("proxy_ssh_host_key")
    return {
        "domain": domain,
        "enabled": proxy_enabled(),
        "proxy_url": f"https://{domain}/v1" if domain else "",
        "client_base_url": client_api_base(),
        "upstream_url": upstream_root() + "/v1",
        "ssh_host": get_setting("proxy_ssh_host"),
        "ssh_port": ssh_port(),
        "ssh_user": get_setting("proxy_ssh_user") or "root",
        "ssh_public_key": get_setting("proxy_ssh_public_key"),
        "ssh_host_key": _fingerprint(host_key) if host_key else "",
        "caddyfile": text,
        "version": version,
        "deploy": deploy_state(),
        "check": _load_json("proxy_check"),
    }
