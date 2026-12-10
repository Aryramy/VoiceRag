import os
from pathlib import Path
from app.config import (
    Settings,
    resolve_config_version_path,
    resolve_data_dir,
    resolve_env_file_path,
)
from app.core.database import _resolve_app_db_path
from app.graph.workflow import get_checkpoint_db_path
from app.api.upload import _resolve_upload_dir


def test_dev_defaults_unchanged_without_voicerag_data_dir(monkeypatch):
    for k in (
        "VOICERAG_DATA_DIR",
        "VOICERAG_ENV_FILE",
        "VOICERAG_APP_DB_PATH",
        "VOICERAG_CHECKPOINT_DB_PATH",
        "VOICERAG_UPLOAD_DIR",
        "AUTH_DB_URL",
        "QDRANT_STORAGE_PATH",
        "OFFLINE_QDRANT_PATH",
        "VOICERAG_BRANDING_DIR",
    ):
        monkeypatch.delenv(k, raising=False)

    assert resolve_data_dir() is None
    assert Path(resolve_env_file_path()).name == ".env"
    assert Path(resolve_config_version_path()).name == ".config_version.json"
    assert str(get_checkpoint_db_path()).replace("\\", "/") in (
        "data/langgraph_checkpoints.db",
        "./data/langgraph_checkpoints.db",
    )
    assert Path(_resolve_app_db_path()).name == "app.db"
    assert Path(_resolve_upload_dir()).name == "knowledge_base"

    s = Settings(_env_file=None)
    assert s.AUTH_DB_URL == "sqlite:///./data/voicerag_auth.db"
    assert s.QDRANT_STORAGE_PATH == "./qdrant_storage"
    assert s.OFFLINE_QDRANT_PATH == "./qdrant_local_db"
    assert s.VOICERAG_BRANDING_DIR == "./data/branding"


def test_portable_data_dir_isolates_all_mutable_paths(monkeypatch, tmp_path):
    data_dir = (tmp_path / "VoiceRagData").resolve()
    for k in (
        "VOICERAG_ENV_FILE",
        "VOICERAG_APP_DB_PATH",
        "VOICERAG_CHECKPOINT_DB_PATH",
        "VOICERAG_UPLOAD_DIR",
        "AUTH_DB_URL",
        "QDRANT_STORAGE_PATH",
        "OFFLINE_QDRANT_PATH",
        "VOICERAG_BRANDING_DIR",
    ):
        monkeypatch.delenv(k, raising=False)

    monkeypatch.setenv("VOICERAG_DATA_DIR", str(data_dir))
    assert resolve_data_dir() == data_dir
    assert Path(resolve_env_file_path()) == data_dir / ".env"
    assert Path(resolve_config_version_path()) == data_dir / ".config_version.json"
    assert Path(_resolve_app_db_path()) == data_dir / "data" / "app.db"
    assert get_checkpoint_db_path() == data_dir / "data" / "langgraph_checkpoints.db"
    assert Path(_resolve_upload_dir()) == data_dir / "data" / "knowledge_base"

    s = Settings(_env_file=None)
    assert s.AUTH_DB_URL == f"sqlite:///{(data_dir / 'data' / 'voicerag_auth.db').as_posix()}"
    assert Path(s.QDRANT_STORAGE_PATH) == data_dir / "qdrant_storage"
    assert Path(s.OFFLINE_QDRANT_PATH) == data_dir / "qdrant_local_db"
    assert Path(s.VOICERAG_BRANDING_DIR) == data_dir / "data" / "branding"
