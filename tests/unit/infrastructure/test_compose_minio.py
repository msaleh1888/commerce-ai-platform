from pathlib import Path


def test_minio_provision_policy_uses_supported_compose_permissions() -> None:
    compose = Path("docker-compose.yml").read_text()

    assert "mc version enable local/commerce-ai-import-artifacts" in compose
    assert "commerce_ai_import_app" in compose
    assert "s3:ExistingObjectTag/immutable" not in compose


def test_dev_compose_keeps_only_local_infrastructure_in_docker() -> None:
    compose = Path("docker-compose.dev.yml").read_text()

    for service in ("postgres:", "redis:", "qdrant:", "minio:", "minio-provision:"):
        assert service in compose

    assert "\n  api:" not in compose
    assert "\n  worker:" not in compose
    assert "\n  web:" not in compose
