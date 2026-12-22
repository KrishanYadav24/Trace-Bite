from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from trace_bite.persistence.models import registry as r
from trace_bite.persistence.models.investigation import AuditEvent
from trace_bite.persistence.models.runtime import StaffSession

STAFF_COOKIE = "tb_staff"
PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(token_urlsafe(32))


def now():
    return datetime.now(timezone.utc)


def digest(secret: str):
    return sha256(secret.encode()).hexdigest()


def open_database(request: Request):
    if request.app.state.engine is None:
        raise HTTPException(503, "Database is unavailable.")
    with Session(request.app.state.engine) as session:
        yield session


Database = Annotated[Session, Depends(open_database)]


class Throttle:
    def __init__(self):
        self._events = OrderedDict()
        self._lock = Lock()

    def check(self, key, limit=12, seconds=60):
        current = monotonic()
        with self._lock:
            count, end = self._events.pop(key, (0, current + seconds))
            if current >= end:
                count, end = 0, current + seconds
            self._events[key] = (count + 1, end)
            if len(self._events) > 8192:
                self._events.popitem(last=False)
        if count >= limit:
            raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(max(1, int(end - current)))})


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    organisation_id: UUID | None
    roles: tuple[str, ...]
    csrf_token: str
    is_synthetic: bool


def active_memberships(db, user_id):
    instant = now()
    return (
        select(r.Membership)
        .join(r.Organisation, r.Organisation.id == r.Membership.organisation_id)
        .where(
            r.Membership.user_id == user_id, r.Membership.effective_from <= instant,
            or_(r.Membership.effective_to.is_(None), r.Membership.effective_to > instant),
            r.Organisation.retired_at.is_(None),
        )
    )


def verify_password(encoded, supplied):
    try:
        return PASSWORDS.verify(encoded or DUMMY_HASH, supplied) and encoded is not None
    except (VerificationError, InvalidHashError):
        return False


def require_origin(request):
    if request.headers.get("origin") != request.app.state.settings.origin:
        raise HTTPException(403, "Request origin is not allowed.")


def validate_csrf(request, token):
    require_origin(request)
    supplied = request.headers.get("x-csrf-token", "")
    if not compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(403, "Invalid request token.")


def issue_staff_session(db, user_id, organisation_id):
    secret = token_urlsafe(32)
    row = StaffSession(
        token_digest=digest(secret), csrf_token=token_urlsafe(24), user_id=user_id,
        organisation_id=organisation_id, expires_at=now() + timedelta(hours=8),
    )
    db.add(row)
    return secret, row


def principal(request: Request, db: Database):
    secret = request.cookies.get(STAFF_COOKIE)
    row = db.get(StaffSession, digest(secret)) if secret else None
    if not row or row.expires_at <= now():
        raise HTTPException(401, "Sign in to continue.")
    user = db.get(r.User, row.user_id)
    if not user or user.deactivated_at:
        raise HTTPException(401, "Sign in to continue.")
    if row.organisation_id:
        membership = db.scalars(active_memberships(db, user.id).where(r.Membership.organisation_id == row.organisation_id))
        roles = {member.role_code for member in membership}
    else:
        roles = set(db.scalars(select(r.UserRole.role_code).where(r.UserRole.user_id == user.id)))
    if not roles:
        raise HTTPException(403, "This account has no active access.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        validate_csrf(request, row.csrf_token)
    return Principal(user.id, row.organisation_id, tuple(sorted(roles)), row.csrf_token, user.is_synthetic)


def require_role(*allowed):
    def scoped(actor: Annotated[Principal, Depends(principal)]):
        if set(actor.roles).isdisjoint(allowed):
            raise HTTPException(403, "This role cannot perform this action.")
        return actor
    return scoped


def audit(db, actor, action, resource_type, resource_id, outcome="success"):
    db.add(AuditEvent(
        actor_id=actor.user_id, action=action, resource_type=resource_type, resource_id=resource_id,
        outcome=outcome, is_synthetic=actor.is_synthetic,
    ))
