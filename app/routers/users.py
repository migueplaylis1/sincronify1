from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..deps import DB, AdminUser
from ..models import User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..security import hash_password
from ..services.logs import log_event

router = APIRouter(prefix="/api/users", tags=["usuarios"])


@router.get("", response_model=list[UserOut])
def list_users(admin: AdminUser, db: DB):
    return db.scalars(select(User).order_by(User.name)).all()


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, admin: AdminUser, db: DB):
    email = body.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Ya existe un usuario con ese correo")
    user = User(
        name=body.name.strip(),
        email=email,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.flush()
    log_event(db, "INFO", f"Usuario creado: {user.name} ({user.role})", module="usuarios", user_id=admin.id)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, admin: AdminUser, db: DB):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    changes = body.model_dump(exclude_unset=True)
    if user.id == admin.id and (changes.get("is_active") is False or changes.get("role") == "user"):
        raise HTTPException(status_code=400, detail="No puedes desactivarte ni quitarte el rol de administrador")
    if "name" in changes and changes["name"]:
        user.name = changes["name"].strip()
    if "role" in changes and changes["role"]:
        user.role = changes["role"]
    if "is_active" in changes and changes["is_active"] is not None:
        user.is_active = changes["is_active"]
    if changes.get("password"):
        user.password_hash = hash_password(changes["password"])
    log_event(db, "INFO", f"Usuario actualizado: {user.name}", module="usuarios", user_id=admin.id)
    db.commit()
    return user
