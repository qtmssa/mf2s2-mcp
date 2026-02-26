from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


@dataclass(frozen=True)
class ZipResult:
    """打包结果。

    Args:
        zip_path: 生成的 ZIP 文件路径。
        size_bytes: ZIP 文件大小（字节）。
        base64_str: ZIP 的 base64 字符串。
    """

    zip_path: Path
    size_bytes: int
    base64_str: str


def _resolve_manifest_path(path: Path) -> Path:
    if path.is_file():
        if path.name != "manifest.json":
            raise ValueError(f"仅支持 manifest.json 文件: {path}")
        return path
    if path.is_dir():
        candidate = path / "manifest.json"
        if not candidate.exists():
            raise ValueError(f"未找到 manifest.json: {path}")
        return candidate
    raise ValueError(f"manifest 路径不存在: {path}")


def build_metricflow_zip(
    manifest_path: str | Path,
    output_zip: str | Path,
    *,
    size_limit_bytes: int = 1024 * 1024 * 1024,
) -> ZipResult:
    """构建 manifest.json ZIP。

    Args:
        manifest_path: manifest.json 路径或包含 manifest.json 的目录。
        output_zip: 输出 ZIP 路径。
        size_limit_bytes: ZIP 最大字节数，默认 1GB。

    Returns:
        ZipResult: 打包结果。
    """

    manifest = _resolve_manifest_path(Path(manifest_path).resolve())
    zip_path = Path(output_zip).resolve()
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(zip_path, "w", compression=ZIP_DEFLATED) as zip_file:
        zip_file.write(manifest, "manifest.json")

    size_bytes = zip_path.stat().st_size
    if size_bytes > size_limit_bytes:
        zip_path.unlink(missing_ok=True)
        raise ValueError(
            f"ZIP 过大: {size_bytes} bytes，限制 {size_limit_bytes} bytes"
        )

    base64_str = base64.b64encode(zip_path.read_bytes()).decode("ascii")
    return ZipResult(zip_path=zip_path, size_bytes=size_bytes, base64_str=base64_str)


def main() -> None:
    """CLI 入口，用于 Claude Code skill scripts 调用。

    Args:
        --manifest: manifest.json 路径或目录。
        --output: 输出 ZIP 路径。
    """

    import argparse

    parser = argparse.ArgumentParser(description="Build manifest ZIP (base64 output)")
    parser.add_argument("--manifest", required=True, help="manifest.json 路径或目录")
    parser.add_argument("--output", required=True, help="输出 ZIP 路径")
    args = parser.parse_args()

    result = build_metricflow_zip(args.manifest, args.output)
    print(result.base64_str)


if __name__ == "__main__":
    main()
