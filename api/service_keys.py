"""The owner adds, tries, pauses and removes the keys of the outside services. Each change asks for a new code."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field

from api.ai_services import CodeBody, PauseBody, check_code, protected
from api.deps import current_admin
from api.slow_routes import waits
from services import service_keys, two_factor

router = APIRouter(prefix="/api/admin/service-keys", tags=["service-keys"])


class ValuesBody(CodeBody):
    values: dict[str, str] = Field(max_length=8)
    agreed: bool = False


def _page(admin: dict[str, Any], **more: Any) -> dict[str, Any]:
    enabled = two_factor.is_enabled(two_factor.admin_account(str(admin["email"])))
    return {**service_keys.for_admin(), "two_factor": enabled, **more}


@router.get("")
def read(admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return _page(admin)


@router.put("/{service}/key")
@waits
def save_key(service: str, body: ValuesBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """The key is tried before the code is used: a code works only once."""
    account = protected(admin)
    values = service_keys.clean_values(service, body.values, body.agreed)
    trial = service_keys.try_key(service, values)
    if not trial.usable:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"{trial.text} Rien n’a été enregistré.")
    check_code(account, body.code)
    admin["detail"] = service_keys.save_key(service, values, str(admin["email"]))
    return _page(admin, result=trial.text, works=trial.works)


@router.post("/{service}/key/remove")
def remove_key(service: str, body: CodeBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    account = protected(admin)
    service_keys.check_removal(service)
    check_code(account, body.code)
    admin["detail"] = service_keys.remove_key(service)
    return _page(admin)


@router.post("/{service}/pause")
def pause(service: str, body: PauseBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    account = protected(admin)
    service_keys.check_pause(service)
    check_code(account, body.code)
    admin["detail"] = service_keys.pause(service, body.paused, str(admin["email"]))
    return _page(admin)


@router.post("/{service}/try")
@waits
def try_key(service: str, _: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    trial = service_keys.try_key(service)
    return {"result": trial.text, "works": trial.works}
