from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from ..config import get_settings
from ..deps import DB, CurrentUser
from ..models import User
from ..schemas import LoginIn, RegisterIn, UserOut
from ..security import hash_password, verify_password
from ..services.logs import log_event

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, db: DB):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")
    request.session["user_id"] = user.id
    log_event(db, "INFO", "Inicio de sesión", module="auth", user_id=user.id)
    db.commit()
    return user


@router.get("/options")
def auth_options():
    """Información pública para las pantallas de inicio de sesión y registro."""
    return {"allow_registration": settings.allow_registration}


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, request: Request, db: DB):
    """Registro público. El primer usuario de la base queda como administrador; los demás como 'user'."""
    is_first = (db.scalar(select(func.count(User.id))) or 0) == 0
    if not settings.allow_registration and not is_first:
        raise HTTPException(status_code=403, detail="El registro está desactivado")

    email = body.email.strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain:
        raise HTTPException(status_code=400, detail="Escribe un correo válido")
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo")

    user = User(
        name=body.name.strip(),
        email=email,
        password_hash=hash_password(body.password),
        role="admin" if is_first else "user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    request.session["user_id"] = user.id
    log_event(
        db,
        "INFO",
        f"Cuenta creada desde el registro: {email} ({user.role})",
        module="auth",
        user_id=user.id,
    )
    db.commit()
    return user


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user
