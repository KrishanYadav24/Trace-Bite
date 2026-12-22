"""Set passwords for the seeded synthetic staff in a development database."""

import os

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from trace_bite.persistence.models.registry import User
from trace_bite.persistence.models.runtime import Credential
from trace_bite.security import PASSWORDS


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
        for user in users:
            db.merge(Credential(user_id=user.id, password_hash=PASSWORDS.hash(password)))
    print(f"Updated {len(users)} synthetic demo accounts.")


if __name__ == "__main__":
    main()
