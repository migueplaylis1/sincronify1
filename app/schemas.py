from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth y usuarios --------------------------------------------------------


class LoginIn(BaseModel):
    email: str
    password: str


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=200)


class UserOut(ORMModel):
    id: int
    name: str
    email: str
    role: str
    is_active: bool


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8)
    role: Literal["admin", "user"] = "user"


class UserUpdate(BaseModel):
    name: str | None = None
    role: Literal["admin", "user"] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8)


# --- Catálogo ---------------------------------------------------------------


class TrackOut(ORMModel):
    id: int
    spotify_id: str
    uri: str
    name: str
    artist: str
    album: str
    album_image_url: str | None
    duration_ms: int


class PlaylistMini(ORMModel):
    id: int
    spotify_id: str
    name: str
    image_url: str | None
    total_tracks: int
    owner_name: str


class PlaylistOut(PlaylistMini):
    description: str
    genres: list[str]
    synced_at: datetime | None


class PlaylistTrackOut(ORMModel):
    position: int
    track: TrackOut


class PlaylistDetail(PlaylistOut):
    tracks: list[PlaylistTrackOut]


class GenresUpdate(BaseModel):
    genres: list[str]


class ImportIn(BaseModel):
    spotify_ids: list[str] | None = None  # None = importar todas


class TrackFromUrl(BaseModel):
    url: str


# --- Tareas -----------------------------------------------------------------


class BatchItem(BaseModel):
    track_id: int
    scheduled_for: date | None = None
    days_projection: int | None = Field(default=None, ge=0)


class Destination(BaseModel):
    playlist_id: int
    # Posición de inicio (0 = primero). None = al final.
    # Las canciones del lote se insertan consecutivas a partir de esa posición.
    position: int | None = Field(default=None, ge=0)


class AddBatch(BaseModel):
    items: list[BatchItem] = Field(min_length=1)
    destinations: list[Destination] = Field(min_length=1)


class MoveItem(BaseModel):
    track_id: int
    playlist_id: int
    position: int = Field(ge=0)  # posición final deseada (0-based)
    scheduled_for: date | None = None
    days_projection: int | None = Field(default=None, ge=0)


class MoveBatch(BaseModel):
    items: list[MoveItem] = Field(min_length=1)


class TaskOut(ORMModel):
    id: int
    action: str
    status: str
    track: TrackOut
    playlist: PlaylistMini
    position: int | None
    from_position: int | None
    scheduled_for: date
    days_projection: int | None
    attempts: int
    last_error: str | None
    batch_id: str | None
    created_at: datetime
    executed_at: datetime | None


class TaskUpdate(BaseModel):
    position: int | None = Field(default=None, ge=0)
    scheduled_for: date | None = None
    days_projection: int | None = Field(default=None, ge=0)


# --- Configuración ----------------------------------------------------------


class ConfigUpdate(BaseModel):
    sync_interval_hours: int = Field(ge=1, le=168)
