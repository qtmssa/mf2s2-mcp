from mf2s2.config import load_config


def test_load_config_defaults() -> None:
    config = load_config({})
    assert config.host == "127.0.0.1"
    assert config.port == 8000
    assert config.mcp_path == "/mcp"
    assert config.api_key_header == "x-api-key"
    assert config.inbox_dir.endswith("mf2s2_inbox")


def test_load_config_overrides() -> None:
    config = load_config(
        {
            "MF2S2_HOST": "0.0.0.0",
            "MF2S2_PORT": "9000",
            "MF2S2_MCP_PATH": "/custom",
            "MF2S2_API_KEY_HEADER": "X-Token",
            "MF2S2_TIMEOUT_S": "10",
            "MF2S2_INBOX_DIR": "/tmp/mf2s2_inbox",
        }
    )
    assert config.host == "0.0.0.0"
    assert config.port == 9000
    assert config.mcp_path == "/custom"
    assert config.api_key_header == "x-token"
    assert config.timeout_s == 10.0
    assert config.inbox_dir == "/tmp/mf2s2_inbox"
