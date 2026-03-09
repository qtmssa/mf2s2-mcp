from __future__ import annotations

from mf2s2.supersonic.client import SupersonicClient


def test_supersonic_client_does_not_trust_env_proxies() -> None:
    client = SupersonicClient(
        base_url="http://localhost:9090",
        api_key="",
        api_key_header="x-api-key",
        metric_path="/api/v1/metric/",
        timeout_s=1,
    )
    try:
        assert getattr(client._client, "_trust_env", True) is False  # noqa: SLF001
    finally:
        client.close()

