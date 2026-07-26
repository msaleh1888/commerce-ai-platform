from collections.abc import Callable

from redis import Redis
from sqlalchemy import text

from commerce_ai_api.core.config import Settings
from commerce_ai_api.db.session import get_database_runtime


def check_database(settings: Settings) -> None:
    with get_database_runtime().connection() as connection:
        connection.execute(text("SELECT 1"))


def check_redis(settings: Settings) -> None:
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    client.ping()


def collect_readiness_checks(
    settings: Settings,
    checks: dict[str, Callable[[Settings], None]] | None = None,
) -> tuple[dict[str, str], bool]:
    checks = checks or {
        "database": check_database,
        "redis": check_redis,
    }
    results: dict[str, str] = {}

    for name, check in checks.items():
        try:
            check(settings)
        except Exception:
            results[name] = "unavailable"
        else:
            results[name] = "ready"

    return results, all(status == "ready" for status in results.values())
