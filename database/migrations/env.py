import os

from alembic import context
from sqlalchemy import create_engine, pool

from trace_bite.persistence.models import Base


def run_migrations():
    url = os.environ["TRACE_BITE_DATABASE_URL"]
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        if connection.dialect.name != "postgresql":
            raise RuntimeError("The Trace-Bite schema requires PostgreSQL.")
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
