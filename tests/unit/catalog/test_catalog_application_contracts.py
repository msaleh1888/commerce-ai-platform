from pathlib import Path


def test_filter_option_reader_has_one_public_protocol() -> None:
    contracts_path = Path("apps/api/src/commerce_ai_api/modules/catalog/application/contracts.py")

    assert contracts_path.read_text(encoding="utf-8").count("class CatalogProductFilterOptionReader") == 1
