"""Cliente mínimo de la API de Spotify: OAuth y operaciones sobre playlists."""

import base64
import re
import time
from urllib.parse import urlencode

import httpx

from .config import get_settings
from .constants import SPOTIFY_SCOPES

API_BASE = "https://api.spotify.com/v1"
AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"

_TRACK_URL_RE = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?track/|spotify:track:)([A-Za-z0-9]{22})")
_TRACK_ID_RE = re.compile(r"[A-Za-z0-9]{22}")


class SpotifyError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def parse_track_id(value: str) -> str | None:
    value = value.strip()
    match = _TRACK_URL_RE.search(value)
    if match:
        return match.group(1)
    if _TRACK_ID_RE.fullmatch(value):
        return value
    return None


_LINK_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?(track|playlist)/|spotify:(track|playlist):)([A-Za-z0-9]{22})"
)
_SPLIT_RE = re.compile(r"[\s,;]+")


def parse_links(text: str) -> list[tuple[str, str, str]]:
    """Separa un texto en enlaces o IDs de Spotify.

    Devuelve tuplas (tipo, id, texto_original) con tipo 'track', 'playlist' o 'invalid'.
    Los duplicados se eliminan conservando el orden en que aparecen.
    """
    results: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw in _SPLIT_RE.split(text.strip()):
        if not raw:
            continue
        match = _LINK_RE.search(raw)
        if match:
            kind, spotify_id = match.group(1) or match.group(2), match.group(3)
        elif _TRACK_ID_RE.fullmatch(raw):
            kind, spotify_id = "track", raw
        else:
            results.append(("invalid", "", raw))
            continue
        key = (kind, spotify_id)
        if key in seen:
            continue
        seen.add(key)
        results.append((kind, spotify_id, raw))
    return results


def authorization_url(state: str, redirect_uri: str) -> str:
    s = get_settings()
    params = {
        "client_id": s.spotify_client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SPOTIFY_SCOPES,
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _token_request(data: dict) -> dict:
    s = get_settings()
    basic = base64.b64encode(f"{s.spotify_client_id}:{s.spotify_client_secret}".encode()).decode()
    try:
        resp = httpx.post(TOKEN_URL, data=data, headers={"Authorization": f"Basic {basic}"}, timeout=20)
    except httpx.HTTPError as exc:
        raise SpotifyError(f"No se pudo conectar con Spotify: {exc}") from exc
    if resp.status_code != 200:
        raise SpotifyError(f"Spotify rechazó la solicitud de token ({resp.status_code})", resp.status_code)
    return resp.json()


def exchange_code(code: str, redirect_uri: str) -> dict:
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
    )


def refresh_access_token(refresh_token: str) -> dict:
    return _token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})


def _error_message(resp: httpx.Response) -> str:
    try:
        return resp.json().get("error", {}).get("message", resp.text[:200])
    except Exception:
        return resp.text[:200]


class SpotifyClient:
    def __init__(self, access_token: str):
        self._http = httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        segment = get_settings().spotify_items_segment
        self._segment = segment
        # El cuerpo de DELETE usa la clave "items" en la API nueva y "tracks" en la antigua.
        self._items_key = "items" if segment == "items" else "tracks"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self._http.close()

    def _request(self, method: str, path: str, *, params=None, payload=None) -> dict:
        for attempt in range(3):
            try:
                resp = self._http.request(method, path, params=params, json=payload)
            except httpx.HTTPError as exc:
                raise SpotifyError(f"Error de red con Spotify: {exc}") from exc
            if resp.status_code == 429 and attempt < 2:
                time.sleep(min(int(resp.headers.get("Retry-After", "2")), 30))
                continue
            if resp.status_code >= 400:
                raise SpotifyError(
                    f"Spotify respondió {resp.status_code}: {_error_message(resp)}", resp.status_code
                )
            if resp.status_code == 204 or not resp.content:
                return {}
            return resp.json()
        raise SpotifyError("Spotify limitó demasiadas solicitudes; intenta más tarde", 429)

    def _paginate(self, path: str, params: dict | None = None) -> list[dict]:
        items: list[dict] = []
        offset = 0
        while True:
            data = self._request("GET", path, params={**(params or {}), "limit": 50, "offset": offset})
            batch = data.get("items", [])
            items.extend(batch)
            offset += len(batch)
            if not data.get("next") or not batch:
                break
        return items

    # --- Lectura ---------------------------------------------------------

    def me(self) -> dict:
        return self._request("GET", "/me")

    def my_playlists(self) -> list[dict]:
        return self._paginate("/me/playlists")

    def playlist_items(self, playlist_id: str) -> list[dict]:
        raw = self._paginate(
            f"/playlists/{playlist_id}/{self._segment}", params={"additional_types": "track"}
        )
        tracks: list[dict] = []
        for entry in raw:
            if not entry:
                continue
            obj = entry.get("item") or entry.get("track")
            if obj and obj.get("type", "track") == "track" and obj.get("id"):
                tracks.append(obj)
        return tracks

    def get_track(self, track_id: str) -> dict:
        return self._request("GET", f"/tracks/{track_id}")

    def get_playlist_name(self, playlist_id: str) -> str:
        data = self._request("GET", f"/playlists/{playlist_id}", params={"fields": "name"})
        return data.get("name") or "Sin nombre"

    # --- Escritura -------------------------------------------------------

    def add_tracks(self, playlist_id: str, uris: list[str], position: int | None = None) -> dict:
        payload: dict = {"uris": uris}
        if position is not None:
            payload["position"] = position
        return self._request("POST", f"/playlists/{playlist_id}/{self._segment}", payload=payload)

    def remove_tracks(self, playlist_id: str, uris: list[str]) -> dict:
        payload = {self._items_key: [{"uri": uri} for uri in uris]}
        return self._request("DELETE", f"/playlists/{playlist_id}/{self._segment}", payload=payload)

    def move_track(self, playlist_id: str, range_start: int, insert_before: int, range_length: int = 1) -> dict:
        payload = {
            "range_start": range_start,
            "insert_before": insert_before,
            "range_length": range_length,
        }
        return self._request("PUT", f"/playlists/{playlist_id}/{self._segment}", payload=payload)
