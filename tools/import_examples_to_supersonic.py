from __future__ import annotations

import argparse
from pathlib import Path

from mf2s2.config import load_config
from mf2s2.metricflow.manifest import build_metricflow_project
from mf2s2.supersonic.client import SupersonicClient
from mf2s2.supersonic.importer import SupersonicImporter


def _load_token_from_env_file(env_path: Path) -> str:
    if not env_path.exists():
        return ""
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        if raw_line.startswith("MF2S2_SUPERSONIC_JWT_TOKEN="):
            return raw_line.split("=", 1)[1].strip()
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="将 metricflow/examples 导入到 Supersonic（覆盖同名 domain）。")
    parser.add_argument(
        "--manifest",
        default="metricflow/examples/manifest.json",
        help="manifest.json 路径（默认：metricflow/examples/manifest.json）",
    )
    parser.add_argument(
        "--semantic-manifest",
        default="metricflow/examples/semantic_manifest.json",
        help="semantic_manifest.json 路径（默认：metricflow/examples/semantic_manifest.json）",
    )
    args = parser.parse_args()

    cfg = load_config()
    manifest_path = Path(args.manifest).resolve()
    semantic_manifest_path = Path(args.semantic_manifest).resolve()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = SupersonicClient(
        base_url=cfg.supersonic_base_url,
        api_key=cfg.api_key,
        api_key_header=cfg.api_key_header,
        metric_path=cfg.supersonic_metric_path,
        login_key=cfg.supersonic_login_key,
        db_hex_key=cfg.supersonic_db_hex_key,
        timeout_s=cfg.timeout_s,
    )
    try:
        token = _load_token_from_env_file(Path.cwd() / ".env")
        if token:
            client.set_token(token)
        else:
            importer = SupersonicImporter(client)
            importer.login(cfg.supersonic_username, cfg.supersonic_password)

        importer = SupersonicImporter(client)
        summary = importer.import_project(project)
        print(summary)
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())

