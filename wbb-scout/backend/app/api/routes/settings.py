"""Sign in once: Synergy credentials and the AI provider are tested, then saved to the user's settings file.

Secrets go in and never come back out: GET reports only whether each one is set. Every route here is limited to this
computer, because the app has no logins of its own.
"""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import get_settings

LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


def local_only(request: Request) -> None:
    """Reject anything not typed into this computer's own browser tab of the app (other machines, other websites)."""
    host = request.client.host if request.client else ""
    origin = request.headers.get("origin")
    if host not in LOCAL or (origin and urlparse(origin).hostname not in LOCAL):
        raise HTTPException(403, "Settings can only be changed from this computer.")


router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(local_only)])


class SynergyIn(BaseModel):
    client_id: str = Field(min_length=1, max_length=200)
    client_secret: str = Field(min_length=1, max_length=200)


class AIIn(BaseModel):
    provider: str = Field(pattern="^(anthropic|gateway)$")
    api_key: str = Field("", max_length=400)  # empty = keep the saved key
    base_url: str = Field("", max_length=300)
    model: str = Field("", max_length=100)


def _state() -> dict:
    from app import local_settings

    s = get_settings()
    return {
        "settings_file": str(local_settings.path()),
        "synergy": {"configured": s.synergy_configured},
        "ai": {"provider": s.ai_provider, "anthropic_key_set": bool(s.anthropic_api_key),
               "gateway_key_set": bool(s.wbb_ai_api_key), "base_url": s.wbb_ai_base_url,
               "model": s.wbb_ai_model if s.ai_provider == "gateway" else s.assistant_model},
        "assistant_can_change_data": s.wbb_assistant_allow_writes,
    }


@router.get("")
def read():
    return _state()


@router.post("/synergy")
def sign_in_synergy(body: SynergyIn):
    """Check the credentials against Synergy's External API (token, then one small data request), then save them."""
    from app import local_settings
    from app.sources.synergy import SynergyClient, SynergyError

    cid, secret = body.client_id.strip(), body.client_secret.strip()
    trial = get_settings().model_copy(update={"synergy_client_id": cid, "synergy_client_secret": secret})
    try:
        with SynergyClient(trial) as c:
            c._access_token()  # not retried: wrong credentials fail at once
            try:
                seconds = c.ping()
            except Exception as e:
                raise HTTPException(502, "Synergy accepted the sign-in, but the External Basketball API did not answer "
                                         f"({type(e).__name__}: {str(e)[:120]}). Your account may not include External "
                                         "API access, or Synergy is busy. Nothing was saved.") from e
    except SynergyError as e:
        raise HTTPException(400, "Synergy did not accept this client id and secret. Check both with whoever manages "
                                 f"your program's Synergy account. Nothing was saved. ({str(e)[:120]})") from e
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Couldn't reach Synergy ({type(e).__name__}). Check the network and try again.") from e
    local_settings.save({"SYNERGY_CLIENT_ID": cid, "SYNERGY_CLIENT_SECRET": secret})
    return {**_state(), "saved": True, "message": f"Signed in to Synergy (test request took {seconds:.1f} s). You won't be asked again "
                                   "on this computer."}


@router.post("/ai")
def set_ai(body: AIIn):
    """Test the AI provider (and, for a gateway, that the chosen model can call tools), then save it."""
    from app import local_settings

    s = get_settings()
    key = body.api_key.strip()
    if body.provider == "anthropic":
        import anthropic

        key = key or s.anthropic_api_key
        if not key:
            raise HTTPException(400, "Enter an Anthropic API key.")
        try:
            anthropic.Anthropic(api_key=key).models.list(limit=1)
        except anthropic.AuthenticationError as e:
            raise HTTPException(400, "Anthropic rejected this API key. Nothing was saved.") from e
        except anthropic.APIError as e:
            raise HTTPException(502, f"Couldn't check the key with Anthropic ({type(e).__name__}).") from e
        local_settings.save({"WBB_AI_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": key,
                             **({"ASSISTANT_MODEL": body.model} if body.model else {})})
        return {**_state(), "saved": True, "message": "Anthropic key accepted and saved."}

    from app.providers.gateway import Gateway, GatewayError

    key = key or s.wbb_ai_api_key
    base = body.base_url.strip() or s.wbb_ai_base_url
    if not key or not base:
        raise HTTPException(400, "Enter both the API key and the gateway base URL from your toolkit key page.")
    try:
        with Gateway(base, key, timeout=60) as gw:
            models = gw.models()
            model = body.model.strip() or next((m for m in ("claude-sonnet-5-5", "claude-opus-5-5") if m in models), "")
            if not model:
                return {**_state(), "saved": False, "models": models,
                        "message": "The key works. Choose a model from the list, then save again."}
            if model not in models:
                raise HTTPException(400, f"{model} is not in this key's model list.")
            check = gw.check(model)
    except GatewayError as e:
        raise HTTPException(400, f"{e} Nothing was saved.") from e
    if not check["tool_calling"]:
        raise HTTPException(400, f"{model} answered but did not call a tool through this gateway, and the assistant "
                                 "needs tool calling to look anything up. Choose another model. Nothing was saved.")
    local_settings.save({"WBB_AI_PROVIDER": "gateway", "WBB_AI_BASE_URL": base.rstrip("/"), "WBB_AI_API_KEY": key,
                         "WBB_AI_MODEL": model})
    return {**_state(), "saved": True, "models": models,
            "message": f"Connected. {model} streams and calls tools through the gateway."}


# ---- data load and app updates -------------------------------------------------------------------------------------

class LoadIn(BaseModel):
    scope: str = Field("full", pattern="^(full|quick|update)$")
    datasets: list[str] | None = None     # the optional datasets to keep; omit to use the saved choice


class PrefsIn(BaseModel):
    datasets: list[str] | None = None
    auto_days: int | None = Field(None, ge=0, le=60)   # 0 = never update automatically


@router.get("/load")
def load_read():
    from app.updater import load_status

    return load_status()


@router.post("/load")
def load_start(body: LoadIn):
    """Download every dataset in the background. Safe to press again: it continues where it stopped."""
    from app.updater import UpdateError, start_load

    try:
        return start_load(body.scope, body.datasets)
    except UpdateError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/update")
def update_check():
    from app.updater import check

    return check()


@router.post("/update")
def update_install():
    from app.updater import UpdateError, install

    try:
        return install()
    except UpdateError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"The update could not be downloaded ({type(e).__name__}). Nothing was changed.") from e


@router.put("/load/prefs")
def load_prefs(body: PrefsIn):
    """Which optional datasets to keep, and how often to check for new data without being asked."""
    from app.updater import load_status, save_prefs

    save_prefs(**{k: v for k, v in body.model_dump().items() if v is not None})
    return load_status()
