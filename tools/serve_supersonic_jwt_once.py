from __future__ import annotations

import argparse
import http.server
import re
import secrets
import socketserver
import threading
from pathlib import Path


def _load_token_from_env_file(env_path: Path) -> str:
    if not env_path.exists():
        return ""
    text = env_path.read_text(encoding="utf-8")
    m = re.search(r"^MF2S2_SUPERSONIC_JWT_TOKEN=(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "从本地 .env 读取 MF2S2_SUPERSONIC_JWT_TOKEN，并在 127.0.0.1 上临时暴露一次性 URL（供浏览器脚本取回并写入 localStorage）。"
        )
    )
    parser.add_argument(
        "--env",
        default=".env",
        help="包含 MF2S2_SUPERSONIC_JWT_TOKEN 的 .env 路径（默认：.env）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        help="等待请求的超时时间（秒，默认 60）",
    )
    args = parser.parse_args()

    token = _load_token_from_env_file(Path(args.env))
    if not token:
        raise SystemExit("未找到 MF2S2_SUPERSONIC_JWT_TOKEN，请先写入 .env。")

    secret = secrets.token_urlsafe(16)
    secret_path = f"/{secret}"
    done = threading.Event()

    def make_handler(token_value: str, expected_path: str):
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path != expected_path:
                    self.send_response(404)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(token_value.encode("utf-8"))
                done.set()

        return Handler

    handler = make_handler(token, secret_path)
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as server:
        port = server.server_address[1]
        print(f"READY http://127.0.0.1:{port}{secret_path}", flush=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        done.wait(args.timeout)
        server.shutdown()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
