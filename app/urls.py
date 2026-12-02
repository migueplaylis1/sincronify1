"""Calcula la URL pública de la app, útil en Vercel donde cada despliegue tiene su dirección."""

from fastapi import Request

from .config import get_settings


def public_base_url(request: Request) -> str:
    settings = get_settings()
    if settings.frontend_url:
        return settings.frontend_url.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}"


def spotify_redirect_uri(request: Request) -> str:
    settings = get_settings()
    if settings.spotify_redirect_uri:
        return settings.spotify_redirect_uri
    return f"{public_base_url(request)}/api/spotify/callback"
