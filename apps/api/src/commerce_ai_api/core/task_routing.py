from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskRoute:
    task_name: str
    queue: str
    routing_key: str


PROCESS_IMPORT_ROUTE = TaskRoute(
    task_name="commerce_ai_worker.process_import",
    queue="commerce_ai",
    routing_key="commerce_ai",
)

DISPATCH_DUE_IMPORTS_ROUTE = TaskRoute(
    task_name="commerce_ai_worker.dispatch_due_imports",
    queue="commerce_ai",
    routing_key="commerce_ai",
)
