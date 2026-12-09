"""Админка: свой прокси-сервер для клиентов (домен сервиса вместо router.cheap)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_admin
from app.proxy_server import (
    ProxyError,
    admin_state,
    generate_ssh_key,
    run_check,
    save_settings,
    set_enabled,
    start_deploy,
)

router = APIRouter(dependencies=[Depends(require_admin)])


class ProxySettingsIn(BaseModel):
    domain: str = Field(default="", max_length=253)
    ssh_host: str = Field(default="", max_length=253)
    ssh_port: int = Field(default=22, ge=1, le=65535)
    ssh_user: str = Field(default="root", max_length=32)


class ProxyDeployIn(BaseModel):
    # Только чтобы один раз прописать SSH-ключ на сервере; не сохраняется.
    password: str = Field(default="", max_length=200)


class ProxyEnableIn(BaseModel):
    enabled: bool


def _fail(exc: ProxyError, status: int = 422) -> HTTPException:
    # Текст ошибки показываем в админке как есть.
    return HTTPException(status_code=status, detail=exc.message)


@router.get("/proxy")
def read_proxy() -> dict:
    return admin_state()


@router.put("/proxy")
def write_proxy(body: ProxySettingsIn) -> dict:
    try:
        save_settings(body.domain, body.ssh_host, body.ssh_port, body.ssh_user)
    except ProxyError as exc:
        raise _fail(exc) from exc
    return admin_state()


@router.post("/proxy/ssh-key")
def create_ssh_key() -> dict:
    generate_ssh_key()
    return admin_state()


@router.post("/proxy/deploy")
def deploy_proxy(body: ProxyDeployIn) -> dict:
    try:
        start_deploy(body.password)
    except ProxyError as exc:
        raise _fail(exc, 409 if exc.code == "deploy_running" else 422) from exc
    return admin_state()


@router.post("/proxy/check")
def check_proxy() -> dict:
    run_check()
    return admin_state()


@router.post("/proxy/enable")
def enable_proxy(body: ProxyEnableIn) -> dict:
    try:
        set_enabled(body.enabled)
    except ProxyError as exc:
        raise _fail(exc, 409) from exc
    return admin_state()
