import getpass

import psycopg
from pgvector.psycopg import register_vector
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


def main():
    password = getpass.getpass("PostgreSQL password: ")

    connection_args = {
        "host": "localhost",
        "port": 5433,
        "dbname": "visionassist_test",
        "user": "postgres",
        "password": password,
        "connect_timeout": 5,
    }

    with psycopg.connect(**connection_args) as connection:
        register_vector(connection)

        version = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()

        if not version:
            raise RuntimeError("pgvector is not enabled")

        print("Psycopg connection: PASSED")
        print("pgvector server version:", version[0])

        query = [1.0, 0.0] + [0.0] * 382

        dimensions = connection.execute(
            "SELECT vector_dims(%s::vector)",
            (query,),
        ).fetchone()[0]

        assert dimensions == 384
        print("384-dimensional vector binding: PASSED")

    url = URL.create(
        "postgresql+psycopg",
        username="postgres",
        password=password,
        host="localhost",
        port=5433,
        database="visionassist_test",
    )

    engine = create_engine(url, connect_args={"connect_timeout": 5})

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            assert result == "visionassist_test"
            print("SQLAlchemy connection: PASSED")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
