from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver


def normalize_postgres_url(database_url: str) -> str:
    """Normalize SQLAlchemy/asyncpg Postgres URLs into a psycopg-compatible DSN."""
    parts = urlsplit(database_url)
    scheme = parts.scheme
    if scheme.startswith("postgresql+"):
        scheme = "postgresql"
    elif scheme == "postgres":
        scheme = "postgresql"

    query_params = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "ssl" in query_params and "sslmode" not in query_params:
        query_params["sslmode"] = query_params.pop("ssl")

    return urlunsplit((
        scheme,
        parts.netloc,
        parts.path,
        urlencode(query_params),
        parts.fragment,
    ))


@asynccontextmanager
async def init_checkpointer(
    database_url: str,
) -> AsyncGenerator[AsyncPostgresSaver, None]:
    postgres_url = normalize_postgres_url(database_url)
    async with AsyncPostgresSaver.from_conn_string(postgres_url) as checkpointer:
        await checkpointer.setup()
        yield checkpointer
