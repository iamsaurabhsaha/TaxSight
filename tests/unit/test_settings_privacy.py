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


def test_refused_permission_tightening_does_not_block_startup(tmp_path, monkeypatch):
    """Sandboxed launchers can allow reads and writes but refuse chmod."""
    from pathlib import Path

    from ai_tax_prep.config import settings as settings_module

    data_dir = tmp_path / ".taxsight"
    data_dir.mkdir(mode=0o755)
    monkeypatch.setattr(settings_module, "APP_DIR", data_dir)

    def refuse(self, mode, *, follow_symlinks=True):
        raise PermissionError(1, "Operation not permitted", str(self))

    monkeypatch.setattr(Path, "chmod", refuse)
    configured = Settings(db_path=data_dir / "tax_prep.db", _env_file=None)

    configured.ensure_app_dir()  # must not raise

    assert settings_module.restrict_permissions(data_dir, 0o700) is False
    assert data_dir.is_dir()


def test_restrict_permissions_skips_chmod_when_already_private(tmp_path, monkeypatch):
    from pathlib import Path

    from ai_tax_prep.config.settings import restrict_permissions

    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    private.chmod(0o700)
    monkeypatch.setattr(Path, "chmod", lambda *args, **kwargs: pytest.fail("chmod should not be called"))

    assert restrict_permissions(private, 0o700) is True
