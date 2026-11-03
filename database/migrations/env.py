"""Alembic environment for the single shared database."""

from alembic import context

from database.base import Base
from database.session import get_engine
import database.models  # Registers approved models with Base.metadata.

# Model-registration rule:
# Import every approved backend and multimedia ORM model here before
# autogenerating a revision. All models must inherit from database.base.Base.
# No application models exist in this initial foundation yet.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = get_engine().url

    context.configure(
        url=url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = get_engine()

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
