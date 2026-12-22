from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from trace_bite.persistence.models import registry as r
from trace_bite.persistence.models.runtime import Credential, StaffSession
from trace_bite.security import (
    Database, Principal, STAFF_COOKIE, active_memberships, audit, digest, issue_staff_session,
    principal, require_origin, verify_password,
)
from trace_bite.uploads import store_upload

router = APIRouter(prefix="/api/v1")
Actor = Annotated[Principal, Depends(principal)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=250)
    organisation_code: str | None = Field(default=None, max_length=80)


def view(actor):
    return {"principal_id": actor.user_id, "roles": actor.roles, "active_org_id": actor.organisation_id,
            "csrf_token": actor.csrf_token, "is_synthetic": actor.is_synthetic}


@router.post("/auth/session")
def login(data: Login, request: Request, response: Response, db: Database):
    require_origin(request)
    host = request.client.host if request.client else "unknown"
    request.app.state.throttle.check(("login-ip", host), limit=36)
    request.app.state.throttle.check(("login-user", host, data.username.casefold()))
    user = db.scalar(select(r.User).where(r.User.handle == data.username))
    cred = db.get(Credential, user.id) if user else None
    if not verify_password(cred.password_hash if cred else None, data.password) or user.deactivated_at:
        if user:
            audit(db, Principal(user.id, None, (), "", user.is_synthetic), "login", "user", user.id, "denied")
            db.commit()
        raise HTTPException(401, "Sign-in details are incorrect.")
    members = list(db.scalars(active_memberships(db, user.id)))
    organisations = {member.organisation_id for member in members}
    if data.organisation_code:
        org = db.scalar(select(r.Organisation.id).where(r.Organisation.code == data.organisation_code))
        if org not in organisations:
            raise HTTPException(403, "This organisation is unavailable to this account.")
    elif len(organisations) <= 1:
        org = next(iter(organisations), None)
    else:
        raise HTTPException(409, "Enter an organisation code to choose a workspace.")
    roles = (
        {member.role_code for member in members if member.organisation_id == org}
        if org else set(db.scalars(select(r.UserRole.role_code).where(r.UserRole.user_id == user.id)))
    )
    if not roles:
        raise HTTPException(403, "This account has no active access.")
    prior = request.cookies.get(STAFF_COOKIE)
    if prior:
        db.execute(delete(StaffSession).where(StaffSession.token_digest == digest(prior)))
    secret, session = issue_staff_session(db, user.id, org)
    actor = Principal(user.id, org, tuple(sorted(roles)), session.csrf_token, user.is_synthetic)
    audit(db, actor, "login", "user", user.id)
    db.commit()
    response.set_cookie(STAFF_COOKIE, secret, max_age=28800, httponly=True, samesite="lax",
                        secure=request.app.state.settings.secure_cookies, path="/api/v1")
    return view(actor)


@router.get("/auth/me")
def me(actor: Actor):
    return view(actor)


@router.post("/auth/logout", status_code=204, response_class=Response)
def logout(request: Request, response: Response, db: Database, actor: Actor):
    db.execute(delete(StaffSession).where(StaffSession.token_digest == digest(request.cookies[STAFF_COOKIE])))
    audit(db, actor, "logout", "user", actor.user_id)
    db.commit()
    response.delete_cookie(STAFF_COOKIE, path="/api/v1", httponly=True, samesite="lax",
                           secure=request.app.state.settings.secure_cookies)


@router.get("/workspace")
def workspace(db: Database, actor: Actor):
    org = db.get(r.Organisation, actor.organisation_id) if actor.organisation_id else None
    return {"roles": actor.roles, "organisation": ({"id": org.id, "name": org.name, "type": org.kind} if org else None)}


@router.get("/organizations/{org_id}")
def organization(org_id: str, db: Database, actor: Actor):
    if str(actor.organisation_id) != org_id:
        raise HTTPException(404, "Organisation was not found.")
    org = db.get(r.Organisation, actor.organisation_id)
    return {"id": org.id, "name": org.name, "type": org.kind, "code": org.code}


UPLOAD_ROLES = {
    "hospital": "hospital_representative",
    "laboratory": "laboratory_representative",
    "purchase": "restaurant_representative",
    "supplier_support": "supplier_representative",
}


@router.post("/uploads", status_code=201)
async def upload(
    request: Request, db: Database, actor: Actor, file: Annotated[UploadFile, File()],
    purpose: Annotated[Literal["hospital", "laboratory", "purchase", "supplier_support"], Form()],
):
    if not actor.organisation_id or UPLOAD_ROLES[purpose] not in actor.roles:
        raise HTTPException(403, "This role cannot upload documents for that purpose.")
    saved = await store_upload(db, request.app.state.settings, file, purpose, actor=actor)
    audit(db, actor, "stage_private_upload", "upload", saved.id)
    db.commit()
    return {"id": saved.id, "state": "staged", "media_type": saved.media_type, "size_bytes": saved.size_bytes}
