from __future__ import annotations

from pathlib import Path
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.metricflow_unzip import unzip_metricflow_zip
from tools.metricflow_zip import build_metricflow_zip


FIXTURE_MANIFEST = Path(__file__).resolve().parents[1] / "fixtures" / "manifest_sample.json"


def _write_manifest(path: Path) -> None:
    content = FIXTURE_MANIFEST.read_text(encoding="utf-8")
    path.write_text(content, encoding="utf-8")


def test_build_and_unzip_metricflow_zip(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    output_zip = tmp_path / "metricflow.zip"

    result = build_metricflow_zip(manifest_path, output_zip)

    assert result.zip_path.exists()
    assert result.size_bytes < 1024 * 1024 * 1024

    unzip_root = tmp_path / "unzipped"
    unzip_result = unzip_metricflow_zip(result.zip_path, unzip_root)

    assert unzip_result.manifest_path.exists()
    assert unzip_result.manifest_path.name == "manifest.json"

    with zipfile.ZipFile(result.zip_path, "r") as zip_ref:
        names = [name.lower() for name in zip_ref.namelist()]
        assert "manifest.json" in names


def test_build_metricflow_zip_missing_required(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir(parents=True, exist_ok=True)

    with pytest.raises(ValueError, match="manifest.json"):
        build_metricflow_zip(project_root, tmp_path / "metricflow.zip")


def test_build_metricflow_zip_size_limit(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    output_zip = tmp_path / "metricflow.zip"

    with pytest.raises(ValueError, match="ZIP 过大"):
        build_metricflow_zip(manifest_path, output_zip, size_limit_bytes=1)
