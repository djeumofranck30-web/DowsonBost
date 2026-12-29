"""The owner chooses the AI service and its keys. Each change asks for a new code of the two-factor authentication."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps import current_admin
from api.slow_routes import waits
from services import ai_services, two_factor

router = APIRouter(prefix="/api/admin/ai-services", tags=["ai-services"])


class CodeBody(BaseModel):
    code: str = Field(default="", max_length=40)


class KeyBody(CodeBody):
    key: str = Field(max_length=1000)


class PauseBody(CodeBody):
    paused: bool


class ChoiceBody(CodeBody):
    service: str = Field(default="", max_length=40)
    adults_only: bool = False


class MinorsBody(BaseModel):
    no_training: bool


def protected(admin: dict[str, Any]) -> str:
    account = two_factor.admin_account(str(admin["email"]))
    if not two_factor.is_enabled(account):
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Activez d’abord votre double authentification.")
    return account


def check_code(account: str, code: str) -> None:
    try:
        two_factor.check_code(account, code)
    except two_factor.TwoFactorError as exc:
        # Not 401: the interface would close the session.
        refused = exc.status == status.HTTP_401_UNAUTHORIZED
        raise HTTPException(status.HTTP_400_BAD_REQUEST if refused else exc.status, detail=str(exc)) from exc


def _page(admin: dict[str, Any], **more: Any) -> dict[str, Any]:
    enabled = two_factor.is_enabled(two_factor.admin_account(str(admin["email"])))
    return {**ai_services.for_admin(), "two_factor": enabled, **more}


@router.get("")
def read(admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return _page(admin)


@router.put("")
def choose(body: ChoiceBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    account = protected(admin)
    # Before the code, which works only once.
    ai_services.check_choice(body.service, body.adults_only)
    check_code(account, body.code)
    admin["detail"] = ai_services.choose(body.service, body.adults_only)
    return _page(admin)


@router.put("/minors")
def say_no_training(body: MinorsBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """What the parents read about Mistral. No code: neither a key nor a service changes."""
    admin["detail"] = ai_services.say_no_training(body.no_training)
    return _page(admin)


@router.put("/{service}/key")
@waits
def save_key(service: str, body: KeyBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """The key is tried before the code is used: a code works only once."""
    account = protected(admin)
    key = ai_services.clean_key(service, body.key)
    result = ai_services.try_key(service, key)
    text = ai_services.result_text(service, result)
    if result in (ai_services.REFUSED, ai_services.AWAY):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"{text} Rien n’a été enregistré.")
    check_code(account, body.code)
    admin["detail"] = ai_services.save_key(service, key, str(admin["email"]))
    return _page(admin, result=text, works=result == ai_services.OK)


@router.post("/{service}/key/remove")
def remove_key(service: str, body: CodeBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    account = protected(admin)
    ai_services.check_removal(service)
    check_code(account, body.code)
    admin["detail"] = ai_services.remove_key(service)
    return _page(admin)


@router.post("/{service}/pause")
def pause(service: str, body: PauseBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    account = protected(admin)
    ai_services.check_pause(service, body.paused)
    check_code(account, body.code)
    admin["detail"] = ai_services.pause(service, body.paused, str(admin["email"]))
    return _page(admin)


@router.post("/{service}/try")
@waits
def try_key(service: str, _: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    result = ai_services.try_key(service)
    return {"result": ai_services.result_text(service, result), "works": result == ai_services.OK}
