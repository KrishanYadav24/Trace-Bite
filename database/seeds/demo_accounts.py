"""Set passwords for the seeded synthetic staff in a development database."""

import os

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from trace_bite.persistence.models.investigation import Investigation, InvestigationAssignment
from trace_bite.persistence.models.registry import User, UserRole
from trace_bite.persistence.models.runtime import Credential
from trace_bite.security import PASSWORDS


def demo_reviewer(db):
    handle = "synthetic-platform-reviewer"
    db.execute(insert(User).values(handle=handle, is_synthetic=True).on_conflict_do_nothing(index_elements=["handle"]))
    reviewer = db.scalar(select(User).where(User.handle == handle, User.is_synthetic.is_(True), User.deactivated_at.is_(None)))
    if not reviewer:
        raise SystemExit("The synthetic reviewer account is unavailable.")
    db.execute(insert(UserRole).values(user_id=reviewer.id, role_code="reviewer", is_synthetic=True)
               .on_conflict_do_nothing(index_elements=["user_id", "role_code"]))
    assignments = [dict(investigation_id=key, user_id=reviewer.id, role_code="reviewer", is_synthetic=True)
                   for key in db.scalars(select(Investigation.id).where(Investigation.is_synthetic.is_(True)))]
    if assignments:
        db.execute(insert(InvestigationAssignment).values(assignments).on_conflict_do_nothing(
            index_elements=["investigation_id", "user_id", "role_code"],
        ))
    return reviewer


def main():
    if os.getenv("TRACE_BITE_ENV") != "development":
        raise SystemExit("Demo account setup requires TRACE_BITE_ENV=development.")
    password = os.environ.get("TRACE_BITE_DEMO_PASSWORD", "")
    if len(password) < 12 or len(password) > 250:
        raise SystemExit("Set TRACE_BITE_DEMO_PASSWORD to 12–250 characters.")
    engine = create_engine(os.environ["TRACE_BITE_DATABASE_URL"])
    with Session(engine) as db, db.begin():
        users = db.scalars(select(User).where(User.is_synthetic.is_(True), User.deactivated_at.is_(None))).all()
        if not users:
            raise SystemExit("Load the synthetic seed first.")
        reviewer = demo_reviewer(db)
        if reviewer not in users:
            users.append(reviewer)
        for user in users:
            db.merge(Credential(user_id=user.id, password_hash=PASSWORDS.hash(password)))
    print(f"Updated {len(users)} synthetic demo accounts.")


if __name__ == "__main__":
    main()
