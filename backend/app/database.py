import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg_pool import ConnectionPool


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def parametros() -> dict:
    return {
        "host": os.getenv("POSTGRES_HOST", "localhost"),
        "port": int(os.getenv("POSTGRES_PORT", "5432")),
        "dbname": os.getenv("POSTGRES_DB", "cgp"),
        "user": os.getenv("POSTGRES_USER", "cgp"),
        "password": os.getenv("POSTGRES_PASSWORD", "cgp_local"),
        "connect_timeout": 5,
    }


pool: ConnectionPool | None = None


def connect() -> psycopg.Connection:
    return psycopg.connect(**parametros())


@contextmanager
def pool_api() -> Iterator[None]:
    global pool
    conexoes = ConnectionPool(kwargs=parametros(), min_size=8, max_size=16, timeout=5, open=False)
    with conexoes:
        conexoes.wait(timeout=10)
        pool = conexoes
        try:
            yield
        finally:
            pool = None


@contextmanager
def conexao_operacao() -> Iterator[psycopg.Connection]:
    conexoes = pool
    if conexoes is None:
        with connect() as conexao:
            yield conexao
    else:
        with conexoes.connection() as conexao:
            yield conexao


def migrate() -> None:
    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migrations:
        raise RuntimeError("Nenhuma migration encontrada.")

    with connect() as connection:
        # Serializa a inicialização quando mais de uma API inicia ao mesmo tempo.
        connection.execute("SELECT pg_advisory_xact_lock(20261012, 1)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS public.schema_migrations (
                version text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        applied = {
            row[0]
            for row in connection.execute(
                "SELECT version FROM public.schema_migrations"
            )
        }
        for migration in migrations:
            if migration.name in applied:
                continue
            connection.execute(migration.read_text(encoding="utf-8"), prepare=False)
            connection.execute(
                "INSERT INTO public.schema_migrations (version) VALUES (%s)",
                (migration.name,),
            )


if __name__ == "__main__":
    migrate()
