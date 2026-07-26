from celery import Celery

from commerce_ai_api.core.task_routing import DISPATCH_DUE_IMPORTS_ROUTE, PROCESS_IMPORT_ROUTE
from commerce_ai_api.db.model_registry import load_persistence_models
from commerce_ai_worker.core.config import WorkerSettings, get_worker_settings


def create_celery_app(settings: WorkerSettings | None = None) -> Celery:
    load_persistence_models()
    settings = settings or get_worker_settings()
    app = Celery(
        "commerce_ai_worker",
        broker=settings.broker_url,
        backend=settings.result_backend,
        include=["commerce_ai_worker.tasks.health", "commerce_ai_worker.tasks.imports"],
    )
    app.conf.update(
        broker_connection_retry_on_startup=True,
        task_always_eager=settings.task_always_eager,
        worker_concurrency=settings.concurrency,
        task_default_queue=PROCESS_IMPORT_ROUTE.queue,
        task_default_routing_key=PROCESS_IMPORT_ROUTE.routing_key,
        task_routes={
            PROCESS_IMPORT_ROUTE.task_name: {
                "queue": PROCESS_IMPORT_ROUTE.queue,
                "routing_key": PROCESS_IMPORT_ROUTE.routing_key,
            },
            DISPATCH_DUE_IMPORTS_ROUTE.task_name: {
                "queue": DISPATCH_DUE_IMPORTS_ROUTE.queue,
                "routing_key": DISPATCH_DUE_IMPORTS_ROUTE.routing_key,
            },
        },
        beat_schedule={
            "dispatch-due-catalog-imports": {
                "task": DISPATCH_DUE_IMPORTS_ROUTE.task_name,
                "schedule": 10.0,
                "options": {
                    "queue": DISPATCH_DUE_IMPORTS_ROUTE.queue,
                    "routing_key": DISPATCH_DUE_IMPORTS_ROUTE.routing_key,
                },
            }
        },
        task_eager_propagates=True,
        task_ignore_result=False,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
    )
    return app


celery_app = create_celery_app()
