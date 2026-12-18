"""Thin client for the Synergy External Basketball API.

Auth is OAuth2 client credentials (see docs/synergy-swagger.json). Every list
endpoint is paginated with skip/take (max 512) and returns
``{"meta": {"pagination": {"totalRecords": n}}, "data": [{"meta":..., "data": {...}}]}``.
``paginate`` unwraps that envelope so callers just get the inner records.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any, Self

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import Settings, get_settings

PAGE_SIZE = 512


class SynergyError(RuntimeError):
    pass


class SynergyClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        if not self.s.synergy_configured:
            raise SynergyError("SYNERGY_CLIENT_ID / SYNERGY_CLIENT_SECRET not set in .env")
        self._token: str | None = None
        self._token_expiry = 0.0
        self._http = httpx.Client(base_url=self.s.synergy_base_url.rstrip("/"), timeout=60)

    # ---- auth -----------------------------------------------------------
    def _access_token(self) -> str:
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        r = httpx.post(
            self.s.synergy_auth_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self.s.synergy_client_id,
                "client_secret": self.s.synergy_client_secret,
                "scope": self.s.synergy_scope,
            },
            timeout=30,
        )
        if r.status_code != 200:
            raise SynergyError(f"token request failed ({r.status_code}): {r.text[:200]}")
        body = r.json()
        self._token = body["access_token"]
        self._token_expiry = time.time() + int(body.get("expires_in", 3600))
        return self._token

    # ---- transport ------------------------------------------------------
    @retry(
        retry=retry_if_exception_type((httpx.TransportError, SynergyError)),
        wait=wait_exponential(min=1, max=30),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def get(self, path: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        r = self._http.get(path, params=params, headers={"Authorization": f"Bearer {self._access_token()}"})
        if r.status_code == 401:
            self._token = None
            raise SynergyError("401 - token rejected, retrying with a fresh token")
        if r.status_code == 429 or r.status_code >= 500:
            raise SynergyError(f"{r.status_code} on {path}")
        r.raise_for_status()
        return r.json()

    def paginate(self, path: str, page_size: int = PAGE_SIZE, **params: Any) -> Iterator[dict]:
        skip = 0
        while True:
            body = self.get(path, skip=skip, take=page_size, **params)
            rows = body.get("data") or []
            for row in rows:
                yield row.get("data", row) if isinstance(row, dict) else row
            total = ((body.get("meta") or {}).get("pagination") or {}).get("totalRecords")
            skip += len(rows)
            if not rows or len(rows) < page_size or (total is not None and skip >= total):
                return

    def ping(self) -> float:
        """Seconds for one tiny data request (the token is fetched first so auth time isn't counted).

        Unlike the list endpoints below this actually sends the request: they return lazy generators.
        """
        self._access_token()
        t = time.monotonic()
        self.get("/api/leagues", skip=0, take=1)
        return time.monotonic() - t

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- endpoints used by the pipeline ---------------------------------
    def leagues(self):
        return self.paginate("/api/leagues")

    def seasons(self, league_id: str):
        return self.paginate(f"/api/leagues/{league_id}/seasons")

    def teams(self, league_id: str):
        return self.paginate(f"/api/leagues/{league_id}/teams")

    def season_player_boxscores(self, season_id: str, **f):
        # this endpoint caps take at 256
        return self.paginate(f"/api/seasons/{season_id}/players/boxscore", page_size=256, **f)

    def player_impact_stats(self, season_id: str, **f):
        return self.paginate("/api/playerimpactstats", seasonId=season_id, **f)

    def player_projections(self, season_id: str, **f):
        return self.paginate("/api/playerprojections", seasonId=season_id, **f)

    def player_roles(self, league_id: str, **f):
        return self.paginate(f"/api/leagues/{league_id}/playerroles", **f)

    def player_play_type_stats(self, season_id: str, play_type: str | None = None, defensive: bool | None = None, **f):
        return self.paginate(
            f"/api/seasons/{season_id}/events/reports/playerplaytypestats",
            playType=play_type, defensive=defensive, **f,
        )

    def transfer_statuses(self, season_id: str, **f):
        return self.paginate(f"/api/seasons/{season_id}/playertransferstatuses", **f)

    def player_careers(self, league_id: str | None = None, season_id: str | None = None, **f):
        return self.paginate("/api/playerCareers", leagueId=league_id, seasonId=season_id, **f)

    def player_comps(self, season_id: str, **f):
        return self.paginate("/api/playercomps", seasonId=season_id, **f)

    def team_adjusted_stats(self, season_id: str, **f):
        return self.paginate("/api/teamadjustedstats", seasonId=season_id, **f)

    def comparison_groups(self, league_id: str):
        return self.paginate("/api/comparisongroups", leagueId=league_id)
