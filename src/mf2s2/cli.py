from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .config import AppConfig, load_config
from .converter import convert_metrics
from .metricflow import load_metricflow_metrics
from .supersonic import SupersonicClient


def _require(value: str, name: str) -> None:
    if not value:
        raise SystemExit(f"{name} 未配置。请设置对应环境变量。")


def _log(message: str) -> None:
    print(message, flush=True)


def _run_server(config: AppConfig) -> None:
    from .mcp_server import run_server

    run_server(config)


def _cmd_convert(args: argparse.Namespace) -> int:
    metrics = load_metricflow_metrics(args.metricflow_path)
    payloads = [payload.to_dict(include_metadata=args.include_metadata) for payload in convert_metrics(metrics)]
    output = {"count": len(payloads), "metrics": payloads}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def _build_supersonic_client(config: AppConfig) -> SupersonicClient:
    return SupersonicClient(
        base_url=config.supersonic_base_url,
        api_key="",
        api_key_header="x-api-key",
        metric_path=config.supersonic_metric_path,
        login_key=config.supersonic_login_key,
        db_hex_key=config.supersonic_db_hex_key,
        timeout_s=config.timeout_s,
    )


def _validate_supersonic_startup(config: AppConfig) -> None:
    _require(config.supersonic_base_url, "MF2S2_SUPERSONIC_BASE_URL")
    _require(config.supersonic_username, "MF2S2_SUPERSONIC_USERNAME")
    _require(config.supersonic_password, "MF2S2_SUPERSONIC_PASSWORD")

    _log("正在校验 Supersonic 连接...")
    client = _build_supersonic_client(config)
    try:
        try:
            client.login(config.supersonic_username, config.supersonic_password)
            _log("Supersonic 登录校验成功。")
        except Exception as exc:
            raise SystemExit(f"Supersonic 登录校验失败: {type(exc).__name__}: {exc}") from exc
        try:
            client.list_domains()
            _log("Supersonic API 访问校验成功。")
        except Exception as exc:
            raise SystemExit(f"Supersonic API 访问校验失败: {type(exc).__name__}: {exc}") from exc
    finally:
        client.close()


def _cmd_import(args: argparse.Namespace) -> int:
    config = load_config()
    _require(config.supersonic_base_url, "MF2S2_SUPERSONIC_BASE_URL")
    _require(config.supersonic_username, "MF2S2_SUPERSONIC_USERNAME")
    _require(config.supersonic_password, "MF2S2_SUPERSONIC_PASSWORD")

    metrics = load_metricflow_metrics(args.metricflow_path)
    payloads = convert_metrics(metrics)

    if args.dry_run:
        output = [payload.to_dict(include_metadata=args.include_metadata) for payload in payloads]
        print(json.dumps({"count": len(output), "metrics": output}, ensure_ascii=False, indent=2))
        return 0

    client = _build_supersonic_client(config)
    try:
        client.login(config.supersonic_username, config.supersonic_password)
        results = []
        for payload in payloads:
            results.append(client.create_metric(payload.to_dict(include_metadata=False)))
        print(json.dumps({"count": len(results), "results": results}, ensure_ascii=False, indent=2))
    finally:
        client.close()
    return 0


def _cmd_serve() -> int:
    config = load_config()
    _validate_supersonic_startup(config)
    _log(f"预检通过，正在启动 MCP 服务: http://{config.host}:{config.port}{config.mcp_path}")
    try:
        _run_server(config)
    except KeyboardInterrupt:
        _log("收到 Ctrl+C，正在退出。")
        return 0
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mf2s2", description="MetricFlow 转 Supersonic 工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_parser = subparsers.add_parser("serve", help="启动 MCP 服务")
    serve_parser.set_defaults(func=lambda _: _cmd_serve())

    convert_parser = subparsers.add_parser("convert", help="转换 MetricFlow 指标定义")
    convert_parser.add_argument(
        "--metricflow-path",
        required=True,
        type=Path,
        help="MetricFlow metrics.yml 路径",
    )
    convert_parser.add_argument(
        "--include-metadata",
        action="store_true",
        help="输出包含 MetricFlow 原始元数据",
    )
    convert_parser.set_defaults(func=_cmd_convert)

    import_parser = subparsers.add_parser("import", help="导入 Supersonic")
    import_parser.add_argument(
        "--metricflow-path",
        required=True,
        type=Path,
        help="MetricFlow metrics.yml 路径",
    )
    import_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅输出将发送的载荷，不调用 API",
    )
    import_parser.add_argument(
        "--include-metadata",
        action="store_true",
        help="dry-run 时输出包含 MetricFlow 原始元数据",
    )
    import_parser.set_defaults(func=_cmd_import)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    normalized_argv = list(sys.argv[1:] if argv is None else argv)
    if not normalized_argv:
        normalized_argv = ["serve"]
    args = parser.parse_args(normalized_argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
