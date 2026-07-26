from __future__ import annotations

import json
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def test_local_compose_contains_infrastructure_only() -> None:
    compose = (REPOSITORY_ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8")

    for service in ("postgres", "redis", "qdrant", "minio", "minio-provision"):
        assert f"  {service}:" in compose
    for application_service in ("api", "web", "worker", "scheduler"):
        assert f"  {application_service}:" not in compose


def test_vscode_has_one_complete_local_runtime_compound() -> None:
    launch = json.loads((REPOSITORY_ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8"))
    compound = next(item for item in launch["compounds"] if item["name"] == "Commerce AI: Local")

    assert compound["preLaunchTask"] == "db: migrate and seed"
    assert set(compound["configurations"]) == {
        "Commerce AI API",
        "Commerce AI Web",
        "Commerce AI Worker",
        "Commerce AI Scheduler",
    }


def test_local_environment_uses_canonical_runtime_names() -> None:
    tasks = (REPOSITORY_ROOT / ".vscode" / "tasks.json").read_text(encoding="utf-8")
    env_example = (REPOSITORY_ROOT / ".env.example").read_text(encoding="utf-8")

    assert "NEXT_PUBLIC_COMMERCE_AI_API_BASE_URL" in tasks
    assert "uvicorn commerce_ai_api.main:app --reload --host 0.0.0.0 --port 8000" in tasks
    assert "NEXT_PUBLIC_COMMERCE_AI_API_URL" not in tasks
    assert "COMMERCE_AI_WORKER_TASK_DEFAULT_QUEUE" not in tasks
    assert "NEXT_PUBLIC_COMMERCE_AI_API_BASE_URL" in env_example
    assert "NEXT_PUBLIC_COMMERCE_AI_API_URL" not in env_example
    assert "COMMERCE_AI_WORKER_TASK_DEFAULT_QUEUE" not in env_example
