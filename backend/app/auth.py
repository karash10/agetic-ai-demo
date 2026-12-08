"""JWT auth with three roles. The token carries the tenant id; routes open a tenant-scoped transaction."""
import time
from dataclasses import dataclass

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

ROLES = ("admin", "consultant", "client_viewer")
_bearer = HTTPBearer(auto_error=False)
TOKEN_TTL_S = 8 * 3600


@dataclass
class User:
    id: str
    tenant_id: str
    role: str
    email: str


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(user: User) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user.id, "tid": user.tenant_id, "role": user.role, "email": user.email,
                       "iat": now, "exp": now + TOKEN_TTL_S}, settings.jwt_secret, algorithm="HS256")


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> User:
    if cred is None:
        raise HTTPException(401, "Missing bearer token")
    try:
        p = jwt.decode(cred.credentials, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    return User(id=p["sub"], tenant_id=p["tid"], role=p["role"], email=p["email"])


def require_role(*allowed: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(403, f"Role '{user.role}' not permitted")
        return user
    return dep
