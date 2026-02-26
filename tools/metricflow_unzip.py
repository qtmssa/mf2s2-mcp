from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class UnzipResult:
    """解压结果。

    Args:
        extract_root: 解压输出目录。
        manifest_path: 解压后的 manifest.json 路径。
    """

    extract_root: Path
    manifest_path: Path


def _safe_extract(zip_path: Path, target: Path) -> None:
    with ZipFile(zip_path, "r") as zip_ref:
        target_resolved = target.resolve()
        for member in zip_ref.infolist():
            member_path = (target / member.filename).resolve()
            if not member_path.is_relative_to(target_resolved):
                raise ValueError("ZIP 路径不安全。")
        zip_ref.extractall(target)


def _resolve_input_root(root: Path) -> Path:
    entries = [p for p in root.iterdir() if not p.name.startswith("__MACOSX")]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return root


def _find_manifest(root: Path) -> Path:
    candidates = [
        path
        for path in root.rglob("manifest.json")
        if "__MACOSX" not in path.parts
    ]
    if not candidates:
        raise ValueError(f"未找到 manifest.json: {root}")
    if len(candidates) > 1:
        raise ValueError("发现多个 manifest.json，请确保 ZIP 内仅包含一个 manifest.json")
    return candidates[0]


def unzip_metricflow_zip(zip_path: str | Path, extract_root: str | Path) -> UnzipResult:
    """解压 manifest ZIP 并解析 manifest.json 路径。

    Args:
        zip_path: ZIP 文件路径。
        extract_root: 解压输出目录。

    Returns:
        UnzipResult: 解压结果。
    """

    zip_file = Path(zip_path).resolve()
    target = Path(extract_root).resolve()
    if not zip_file.exists():
        raise ValueError(f"ZIP 文件不存在: {zip_file}")

    target.mkdir(parents=True, exist_ok=True)
    _safe_extract(zip_file, target)
    project_root = _resolve_input_root(target)
    manifest_path = _find_manifest(project_root)
    return UnzipResult(extract_root=target, manifest_path=manifest_path)


def main() -> None:
    """CLI 入口，用于 Claude Code skill scripts 调用。

    Args:
        --zip: ZIP 文件路径。
        --output: 解压输出目录。
    """

    import argparse

    parser = argparse.ArgumentParser(description="Unzip MetricFlow ZIP")
    parser.add_argument("--zip", required=True, help="ZIP 文件路径")
    parser.add_argument("--output", required=True, help="解压输出目录")
    args = parser.parse_args()

    result = unzip_metricflow_zip(args.zip, args.output)
    print(str(result.manifest_path))


if __name__ == "__main__":
    main()
