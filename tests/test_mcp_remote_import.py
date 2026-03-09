from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile
from zipfile import ZipFile

import httpx
import pytest

from fastmcp.exceptions import ToolError
from mf2s2.mcp_server import (
    _build_existing_project_candidates,
    _build_existing_project_candidates,
    _build_inbox_paths,
    _build_metricflow_project_relaxed,
    _build_dataset_id_map_by_signature,
    _collect_nonstandard_import_warnings,
    _collect_domain_impact_summary,
    _download_with_retry,
    _ensure_local_file,
    _extract_project_version,
    _looks_like_dbt_manifest_payload,
    _load_dbt_configs_from_zip,
    _require_dataset_naming_or_return_plan,
    _persist_restore_snapshot,
    _resolve_restore_snapshot_paths,
)
from mf2s2.metricflow.manifest import MetricFlowProject


def test_build_inbox_paths() -> None:
    """验证归档目录路径结构。

    Args:
        None.

    Returns:
        None.
    """
    base = Path("inbox")
    base_dir, manifest_dir, semantic_dir, design_dir, dbt_dir = _build_inbox_paths(
    base_dir, manifest_dir, semantic_dir, design_dir, dbt_dir = _build_inbox_paths(
        base,
        "20260221",
        "proj",
        "1.0.0",
    )
    assert base_dir.as_posix().endswith("inbox/20260221/proj/1.0.0")
    assert manifest_dir == base_dir / "manifest"
    assert semantic_dir == base_dir / "semantic_manifest"
    assert design_dir == base_dir / "design_doc"
    assert dbt_dir == base_dir / "dbt_project"


def test_load_dbt_configs_from_zip(tmp_path: Path) -> None:
    """验证可从 ZIP 读取 dbt_project.yml 与 profiles.yml。"""
    zip_path = tmp_path / "dbt_project.zip"
    with ZipFile(zip_path, "w") as zip_file:
        zip_file.writestr(
            "project/dbt_project.yml",
            "name: sales_analysis\nprofile: default\n",
        )
        zip_file.writestr(
            "project/profiles.yml",
            "default:\n  target: dev\n  outputs:\n    dev:\n      type: postgres\n      host: localhost\n",
        )

    dbt_project, profiles = _load_dbt_configs_from_zip(zip_path)
    assert dbt_project["name"] == "sales_analysis"
    assert dbt_project["profile"] == "default"
    assert "default" in profiles


def test_load_dbt_configs_from_zip_missing_profiles(tmp_path: Path) -> None:
    """验证 ZIP 缺少 profiles.yml 时报错。"""
    zip_path = tmp_path / "dbt_project.zip"
    with ZipFile(zip_path, "w") as zip_file:
        zip_file.writestr("dbt_project.yml", "name: sales_analysis\nprofile: default\n")

    with pytest.raises(ToolError):
        _load_dbt_configs_from_zip(zip_path)
    assert dbt_dir == base_dir / "dbt_project"


def test_load_dbt_configs_from_zip(tmp_path: Path) -> None:
    """验证可从 ZIP 读取 dbt_project.yml 与 profiles.yml。"""
    zip_path = tmp_path / "dbt_project.zip"
    with ZipFile(zip_path, "w") as zip_file:
        zip_file.writestr(
            "project/dbt_project.yml",
            "name: sales_analysis\nprofile: default\n",
        )
        zip_file.writestr(
            "project/profiles.yml",
            "default:\n  target: dev\n  outputs:\n    dev:\n      type: postgres\n      host: localhost\n",
        )

    dbt_project, profiles = _load_dbt_configs_from_zip(zip_path)
    assert dbt_project["name"] == "sales_analysis"
    assert dbt_project["profile"] == "default"
    assert "default" in profiles


def test_load_dbt_configs_from_zip_missing_profiles(tmp_path: Path) -> None:
    """验证 ZIP 缺少 profiles.yml 时报错。"""
    zip_path = tmp_path / "dbt_project.zip"
    with ZipFile(zip_path, "w") as zip_file:
        zip_file.writestr("dbt_project.yml", "name: sales_analysis\nprofile: default\n")

    with pytest.raises(ToolError):
        _load_dbt_configs_from_zip(zip_path)


def test_extract_project_version() -> None:
    """验证项目名与版本号提取逻辑。

    Args:
        None.

    Returns:
        None.
    """
    manifest = {
        "metadata": {
            "project_name": "demo_project",
            "project_version": "v1.2.3",
        }
    }
    project, version = _extract_project_version(manifest, Path("/tmp/manifest.json"))
    assert project == "demo_project"
    assert version == "v1.2.3"


def test_ensure_local_file_rejects_url() -> None:
    """验证 import_local 拒绝 URL 输入。

    Args:
        None.

    Returns:
        None.
    """
    with pytest.raises(ToolError):
        _ensure_local_file("https://example.com/manifest.json", "manifest_path")


def test_require_dataset_naming_returns_plan_when_missing() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_a",
                "model": "ref('fact_a')",
                "entities": [{"name": "customer", "type": "foreign", "expr": "customer_key"}],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer", "type": "primary", "expr": "customer_key"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )

    payload = _require_dataset_naming_or_return_plan(project, dataset_naming=None)
    assert payload is not None
    assert payload.get("status") == "dataset_naming_required"
    plan = payload.get("dataset_plan")
    assert isinstance(plan, list) and plan
    assert plan[0]["root_model_biz_name"] == "fact_a"


def test_require_dataset_naming_raises_tool_error_when_invalid() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_a",
                "model": "ref('fact_a')",
                "entities": [{"name": "customer", "type": "foreign", "expr": "customer_key"}],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer", "type": "primary", "expr": "customer_key"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )

    with pytest.raises(ToolError) as exc_info:
        _require_dataset_naming_or_return_plan(
            project,
            dataset_naming=[
                {"root_model_biz_name": "fact_a", "name": "在线销售", "biz_name": "销售 数据集"}
            ],
        )
    assert "E_DATASET_BIZNAME_INVALID" in str(exc_info.value)


def test_build_dataset_id_map_by_signature_matches_by_model_set() -> None:
    old_models = [{"id": 1, "bizName": "fact_a"}, {"id": 2, "bizName": "dim_customer"}]
    new_models = [{"id": 11, "bizName": "fact_a"}, {"id": 12, "bizName": "dim_customer"}]
    old_datasets = [
        {
            "id": 101,
            "bizName": "old_name",
            "dataSetDetail": {"dataSetModelConfigs": [{"modelId": 1}, {"modelId": 2}]},
        }
    ]
    new_datasets = [
        {
            "id": 201,
            "bizName": "new_name",
            "dataSetDetail": {"dataSetModelConfigs": [{"modelId": 11}, {"modelId": 12}]},
        }
    ]
    assert (
        _build_dataset_id_map_by_signature(
            old_models=old_models,
            old_datasets=old_datasets,
            new_models=new_models,
            new_datasets=new_datasets,
        )
        == {101: 201}
    )


def test_download_with_retry_retries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """验证下载重试与最终成功写入。

    Args:
        monkeypatch: pytest 的 monkeypatch fixture。
        tmp_path: pytest 的临时目录 fixture。

    Returns:
        None.
    """
    calls = {"count": 0}

    def fake_get(url: str, *, follow_redirects: bool, timeout: float) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 3:
            raise httpx.ConnectError("boom", request=httpx.Request("GET", url))
        return httpx.Response(200, content=b"ok", request=httpx.Request("GET", url))

    monkeypatch.setattr("mf2s2.mcp_server.httpx.get", fake_get)
    monkeypatch.setattr("mf2s2.mcp_server.time.sleep", lambda _: None)

    target = _download_with_retry(
        "https://example.com/manifest.json",
        tmp_path,
        timeout_s=1.0,
        attempts=3,
        sleep_s=0.0,
    )

    assert target.exists()
    assert target.name == "manifest.json"
    assert target.read_bytes() == b"ok"
    assert calls["count"] == 3


def test_build_existing_project_candidates_strong_match() -> None:
    domains = [
        {"id": 1, "name": "other", "bizName": "other"},
        {"id": 2, "name": "adventureworks_sales_analysis", "bizName": "awsa"},
        {"id": 3, "name": "demo", "bizName": "mf_tutorial_project"},
    ]
    class DummyProject:
        name = "adventureworks_sales_analysis"
        semantic_models: list[dict[str, str]] = []
        metrics: list[dict[str, str]] = []

    class DummyClient:
        def list_models(self, domain_id: int) -> list[dict[str, int]]:
            return []

        def list_metrics(self, model_id: int) -> list[dict[str, int]]:
            return []

    candidates = _build_existing_project_candidates(  # type: ignore[arg-type]
        DummyProject(),
        domains,
        DummyClient(),  # type: ignore[arg-type]
    )
    assert candidates
    assert candidates[0]["domain_id"] == 2
    assert candidates[0]["match_level"] == "strong"


def test_build_existing_project_candidates_medium_overlap_match() -> None:
    class DummyProject:
        name = "new_project_v2"
        semantic_models = [{"name": "sales_model"}, {"name": "customer_model"}]
        metrics = [{"name": "total_sales"}, {"name": "customer_count"}]

    domains = [
        {"id": 11, "name": "legacy_project", "bizName": "legacy_project"},
        {"id": 12, "name": "new_project_old", "bizName": "new_project_old"},
    ]

    class DummyClient:
        def list_models(self, domain_id: int) -> list[dict[str, object]]:
            if domain_id == 11:
                return [{"id": 1, "name": "other_model", "bizName": "other_model"}]
            return [
                {"id": 21, "name": "sales_model", "bizName": "sales_model"},
                {"id": 22, "name": "customer_model", "bizName": "customer_model"},
            ]

        def list_metrics(self, model_id: int) -> list[dict[str, object]]:
            if model_id == 21:
                return [{"id": 101, "name": "total_sales", "bizName": "total_sales"}]
            if model_id == 22:
                return [{"id": 102, "name": "customer_count", "bizName": "customer_count"}]
            return []

    candidates = _build_existing_project_candidates(  # type: ignore[arg-type]
        DummyProject(),
        domains,
        DummyClient(),  # type: ignore[arg-type]
    )
    assert candidates
    assert candidates[0]["domain_id"] == 12
    assert candidates[0]["match_level"] == "medium"


def test_build_existing_project_candidates_warn_on_probe_failure() -> None:
    class DummyProject:
        name = "new_project_v2"
        semantic_models = [{"name": "sales_model"}]
        metrics = [{"name": "total_sales"}]

    domains = [{"id": 11, "name": "legacy_project", "bizName": "legacy_project"}]
    warnings: list[str] = []

    class DummyClient:
        def list_models(self, domain_id: int) -> list[dict[str, object]]:
            raise RuntimeError("domain probe failed")

        def list_metrics(self, model_id: int) -> list[dict[str, object]]:
            return []

    _build_existing_project_candidates(  # type: ignore[arg-type]
        DummyProject(),
        domains,
        DummyClient(),  # type: ignore[arg-type]
        warn=warnings.append,
    )
    assert warnings
    assert "弱匹配" in warnings[0]


def test_collect_domain_impact_summary() -> None:
    class DummyClient:
        def list_models(self, domain_id: int) -> list[dict[str, int]]:
            assert domain_id == 99
            return [{"id": 10}, {"id": 20}]

        def list_metrics(self, model_id: int) -> list[dict[str, int]]:
            if model_id == 10:
                return [{"id": 1}, {"id": 2}]
            return [{"id": 3}]

        def list_dimensions(self, model_id: int) -> list[dict[str, int]]:
            if model_id == 10:
                return [{"id": 101}]
            return [{"id": 201}, {"id": 202}]

        def list_datasets(self, domain_id: int) -> list[dict[str, int]]:
            assert domain_id == 99
            return [{"id": 301}]

    summary = _collect_domain_impact_summary(DummyClient(), 99)  # type: ignore[arg-type]
    assert summary == {
        "models": 2,
        "metrics": 3,
        "dimensions": 3,
        "datasets": 1,
    }


def test_build_metricflow_project_relaxed_without_strict_metadata(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    semantic_manifest_path = tmp_path / "semantic_manifest.json"
    manifest_path.write_text(
        '{"metadata":{"project_name":"rollback_demo"},"semantic_models":[],"metrics":[]}',
        encoding="utf-8",
    )
    semantic_manifest_path.write_text(
        '{"semantic_models":[],"metrics":[],"saved_queries":[],"project_configuration":{"time_spines":[]}}',
        encoding="utf-8",
    )

    project = _build_metricflow_project_relaxed(manifest_path, semantic_manifest_path)
    assert project.name == "rollback_demo"
    assert project.semantic_models == []
    assert project.metrics == []


def test_looks_like_dbt_manifest_payload() -> None:
    assert _looks_like_dbt_manifest_payload(
        {
            "metadata": {
                "dbt_version": "1.10.19",
                "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            }
        }
    )
    assert _looks_like_dbt_manifest_payload(
        {"nodes": {"model.demo.orders": {"resource_type": "model"}}}
    )
    assert not _looks_like_dbt_manifest_payload(
        {"metadata": {"project_name": "rollback_demo"}, "semantic_models": []}
    )


def test_collect_nonstandard_import_warnings() -> None:
    class DummyProject:
        semantic_models = [
            {
                "name": "订单（事实）",
                "entities": [{"name": "order_id"}],
                "dimensions": [{"name": "order_id", "label": "订单（主键）"}],
                "measures": [{"name": "amount", "label": "金额(元)"}],
            }
        ]
        metrics = [{"name": "total_sales", "label": "总销售额（含税）"}]

    warnings = _collect_nonstandard_import_warnings(DummyProject())  # type: ignore[arg-type]
    assert len(warnings) == 2
    assert "identifier" in warnings[0]
    assert "禁止字符" in warnings[1]


def test_resolve_restore_snapshot_paths_auto_latest(tmp_path: Path) -> None:
    snapshot_root = tmp_path / "_restore_snapshots"
    project_name = "adventureworks_sales_analysis"
    old_dir = snapshot_root / project_name / "20260227100000_000001"
    new_dir = snapshot_root / project_name / "20260227110000_000001"
    old_dir.mkdir(parents=True, exist_ok=True)
    new_dir.mkdir(parents=True, exist_ok=True)
    (old_dir / "manifest.json").write_text("{}", encoding="utf-8")
    (old_dir / "semantic_manifest.json").write_text("{}", encoding="utf-8")
    (new_dir / "manifest.json").write_text("{}", encoding="utf-8")
    (new_dir / "semantic_manifest.json").write_text("{}", encoding="utf-8")

    resolved_dir, manifest_path, semantic_path = _resolve_restore_snapshot_paths(
        snapshot_root,
        project_name,
    )
    assert resolved_dir == new_dir
    assert manifest_path == new_dir / "manifest.json"
    assert semantic_path == new_dir / "semantic_manifest.json"


def test_persist_restore_snapshot(tmp_path: Path) -> None:
    snapshot_root = tmp_path / "_restore_snapshots"
    manifest_path = tmp_path / "manifest.json"
    semantic_path = tmp_path / "semantic_manifest.json"
    snapshot_sidecar = tmp_path / "supersonic_snapshot.json"
    manifest_path.write_text('{"metadata":{"project_name":"demo"}}', encoding="utf-8")
    semantic_path.write_text('{"semantic_models":[],"metrics":[]}', encoding="utf-8")
    snapshot_sidecar.write_text('{"version":1,"datasets":[],"model_relas":[]}', encoding="utf-8")

    saved_dir = _persist_restore_snapshot(
        snapshot_root,
        "demo_project",
        manifest_path,
        semantic_path,
    )

    assert saved_dir.exists()
    assert (saved_dir / "manifest.json").exists()
    assert (saved_dir / "semantic_manifest.json").exists()
    assert (saved_dir / "supersonic_snapshot.json").exists()
