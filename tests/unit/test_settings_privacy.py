"""Privacy-safe configuration defaults and consent gates."""

import stat

import pytest
from pydantic import ValidationError

from ai_tax_prep.config.settings import Settings


def test_defaults_are_local_only():
    settings = Settings(_env_file=None)

    assert settings.llm_provider == "ollama"
    assert settings.llm_is_local is True
    assert settings.pe_mode == "local"
    assert settings.allow_external_services is False
    assert settings.ui_host == "127.0.0.1"
    assert settings.store_raw_ocr_text is False
    assert settings.store_document_paths is False


def test_cloud_llm_requires_explicit_consent():
    with pytest.raises(ValidationError, match="external"):
        Settings(
            llm_provider="openai",
            allow_external_services=False,
            _env_file=None,
        )


def test_policyengine_api_requires_explicit_consent():
    with pytest.raises(ValidationError, match="PolicyEngine API"):
        Settings(pe_mode="api", allow_external_services=False, _env_file=None)


def test_ui_cannot_bind_to_all_interfaces():
    with pytest.raises(ValidationError, match="loopback"):
        Settings(ui_host="0.0.0.0", _env_file=None)


def test_new_custom_database_directory_is_private(tmp_path):
    settings = Settings(db_path=tmp_path / "private" / "taxsight.db", _env_file=None)

    settings.ensure_app_dir()

    assert stat.S_IMODE(settings.db_path.parent.stat().st_mode) == 0o700


def test_existing_custom_database_parent_permissions_are_not_changed(tmp_path):
    custom_parent = tmp_path / "shared-data"
    custom_parent.mkdir(mode=0o755)
    before = stat.S_IMODE(custom_parent.stat().st_mode)
    settings = Settings(db_path=custom_parent / "taxsight.db", _env_file=None)

    settings.ensure_app_dir()

    assert stat.S_IMODE(custom_parent.stat().st_mode) == before
