from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from app.auth import User, current_user, make_token, verify_password
from app.db.audit import write_audit
from app.db.session import engine, tenant_conn

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn):
    with engine.connect() as c:  # no tenant yet: narrow SECURITY DEFINER lookup
        row = c.execute(text("SELECT * FROM auth_lookup_user(:e)"), {"e": body.email}).mappings().first()
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(401, "Invalid credentials")
    user = User(id=str(row["id"]), tenant_id=str(row["tenant_id"]), role=row["role"], email=row["email"])
    with tenant_conn(user.tenant_id) as conn:
        write_audit(conn, tenant_id=user.tenant_id, actor_id=user.id, action="auth.login",
                    entity_type="user", entity_id=user.id)
    return {"access_token": make_token(user), "token_type": "bearer",
            "user": {"id": user.id, "email": user.email, "role": user.role, "tenant_id": user.tenant_id}}


@router.get("/me")
def me(user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as conn:
        tenant = conn.execute(text("SELECT id, slug, name FROM tenants")).mappings().first()
    return {"user": user.__dict__, "tenant": dict(tenant) if tenant else None}
