"""Settings read the repo-root .env and resolve relative paths against the repo root."""
from __future__ import annotations

from pathlib import Path

import pytest

from docflow.config import REPO_ROOT, Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ("DATABASE_URL", "BLOB_DIR", "PRICING_PATH"):
        monkeypatch.delenv(key, raising=False)


def test_repo_root_is_the_repository():
    assert (REPO_ROOT / "backend" / "src" / "docflow" / "config.py").is_file()
    assert (REPO_ROOT / "config" / "pricing.yaml").is_file()


def test_env_file_is_read_from_the_repo_root():
    assert Path(Settings.model_config["env_file"]) == REPO_ROOT / ".env"


def test_dotenv_is_found_from_any_working_directory(tmp_path, monkeypatch):
    env_file = tmp_path / "root.env"
    env_file.write_text("TAU_CLS=0.75\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path.parent)
    assert Settings(_env_file=env_file).tau_cls == 0.75


def test_relative_paths_resolve_against_repo_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # must not matter
    s = Settings(
        _env_file=None,
        database_url="sqlite:///./data/docflow.db",
        blob_dir="./data/blobs",
        pricing_path="./config/pricing.yaml",
    )
    assert s.database_url == f"sqlite:///{(REPO_ROOT / 'data' / 'docflow.db').as_posix()}"
    assert Path(s.blob_dir) == REPO_ROOT / "data" / "blobs"
    assert Path(s.pricing_path) == REPO_ROOT / "config" / "pricing.yaml"
    assert Path(s.pricing_path).is_file()


def test_defaults_point_into_the_repo():
    s = Settings(_env_file=None)
    assert Path(s.pricing_path) == REPO_ROOT / "config" / "pricing.yaml"
    assert Path(s.blob_dir) == REPO_ROOT / "data" / "blobs"


def test_absolute_paths_are_kept(tmp_path):
    db = (tmp_path / "x.db").as_posix()
    s = Settings(_env_file=None, database_url=f"sqlite:///{db}", blob_dir=str(tmp_path))
    assert s.database_url == f"sqlite:///{db}"
    assert Path(s.blob_dir) == tmp_path


def test_environment_variables_override_dotenv(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("BLOB_DIR=./from-dotenv\n", encoding="utf-8")
    monkeypatch.setenv("BLOB_DIR", str(tmp_path / "from-env"))
    assert Path(Settings(_env_file=env_file).blob_dir) == tmp_path / "from-env"


@pytest.mark.parametrize(
    "url",
    ["sqlite://", "sqlite:///:memory:", "postgresql+psycopg://user:p%40ss@db:5432/docflow"],
)
def test_non_file_database_urls_are_kept(url):
    assert Settings(_env_file=None, database_url=url).database_url == url


def test_sqlite_query_string_is_kept():
    s = Settings(_env_file=None, database_url="sqlite:///./data/x.db?timeout=30")
    assert s.database_url == f"sqlite:///{(REPO_ROOT / 'data' / 'x.db').as_posix()}?timeout=30"
