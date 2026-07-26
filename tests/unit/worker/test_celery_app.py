from commerce_ai_api.core.task_routing import PROCESS_IMPORT_ROUTE
from commerce_ai_worker.celery_app import create_celery_app
from commerce_ai_worker.core.config import WorkerSettings


def test_create_celery_app_uses_worker_settings() -> None:
    settings = WorkerSettings(
        broker_url="redis://example.test:6379/2",
        result_backend="redis://example.test:6379/3",
        task_always_eager=True,
        concurrency=2,
    )

    app = create_celery_app(settings)

    assert app.conf.broker_url == "redis://example.test:6379/2"
    assert app.conf.result_backend == "redis://example.test:6379/3"
    assert app.conf.task_default_queue == PROCESS_IMPORT_ROUTE.queue
    assert app.conf.task_default_routing_key == PROCESS_IMPORT_ROUTE.routing_key
    assert app.conf.task_routes[PROCESS_IMPORT_ROUTE.task_name] == {
        "queue": PROCESS_IMPORT_ROUTE.queue,
        "routing_key": PROCESS_IMPORT_ROUTE.routing_key,
    }
    assert app.conf.task_always_eager is True
    assert app.conf.worker_concurrency == 2
    assert "commerce_ai_worker.tasks.health" in app.conf.include


def test_worker_composition_registers_all_foreign_key_target_tables_in_a_fresh_process() -> None:
    environment = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(["apps/api/src", "apps/worker/src"]),
    }
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from commerce_ai_worker.celery_app import celery_app; "
                "from commerce_ai_api.db.base import Base; "
                "print(','.join(table.name for table in Base.metadata.sorted_tables))"
            ),
        ],
        capture_output=True,
        check=False,
        env=environment,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    tables = set(completed.stdout.strip().split(","))
    assert {
        "catalog_imports",
        "import_artifacts",
        "import_dispatch_outbox",
        "import_lifecycle_audit_events",
        "supplier_products",
        "tenants",
        "users",
    } <= tables
import os
import subprocess
import sys
