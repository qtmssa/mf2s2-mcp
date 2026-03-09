from __future__ import annotations

from typing import Any, Iterable

import httpx

from .encrypt_database_password import encrypt_password as encrypt_database_password
from .encrypt_login_password import encrypt_login_password


class SupersonicClient:
    """Supersonic API 客户端（最小封装）。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        api_key_header: str,
        metric_path: str,
        login_key: str | None = None,
        db_hex_key: str | None = None,
        timeout_s: float = 30,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._metric_path = metric_path if metric_path.startswith("/") else f"/{metric_path}"
        self._headers: dict[str, str] = {}
        if api_key:
            self._headers[api_key_header] = api_key
        self._token: str | None = None
        self._login_key = login_key
        self._db_hex_key = db_hex_key
        # Supersonic 常部署在 localhost / 内网，Windows 环境下若存在 HTTP(S)_PROXY 环境变量，
        # httpx 默认会走代理，导致登录/导入等请求意外超时。这里显式关闭 trust_env。
        self._client = httpx.Client(
            base_url=self._base_url,
            headers=self._headers,
            timeout=timeout_s,
            trust_env=False,
        )

    def close(self) -> None:
        self._client.close()

    def set_token(self, token: str | None) -> None:
        self._token = token
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        else:
            self._headers.pop("Authorization", None)

    def login(self, username: str, password: str, new_password: str | None = None) -> str:
        encrypted_password = encrypt_login_password(password, key_text=self._login_key)
        encrypted_new_password = (
            encrypt_login_password(new_password, key_text=self._login_key)
            if new_password
            else encrypted_password
        )
        payload = {
            "name": username,
            "password": encrypted_password,
            "newPassword": encrypted_new_password,
        }
        token = self._post("/api/auth/user/login", payload, with_auth=False)
        if isinstance(token, str) and token:
            self.set_token(token)
            return token
        raise RuntimeError("登录未返回 token")

    def create_metric(self, payload: dict[str, Any]) -> dict[str, Any]:
        """创建指标（路径可通过环境变量覆盖）。"""

        return self._post(self._metric_path, payload)

    def list_domains(self) -> list[dict[str, Any]]:
        return self._get_list("/api/semantic/domain/getDomainList")

    def create_domain(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/domain/createDomain", payload)

    def update_domain(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/domain/updateDomain", payload)

    def delete_domain(self, domain_id: int) -> None:
        self._delete(f"/api/semantic/domain/deleteDomain/{domain_id}")

    def list_models(self, domain_id: int) -> list[dict[str, Any]]:
        return self._get_list(f"/api/semantic/model/getModelList/{domain_id}")

    def get_model_detail(self, model_id: int) -> dict[str, Any] | None:
        return self._request("GET", f"/api/semantic/model/getModel/{model_id}")

    def create_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/model/createModel", payload)

    def update_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/model/updateModel", payload)

    def delete_model(self, model_id: int) -> None:
        self._delete(f"/api/semantic/model/deleteModel/{model_id}")

    def list_dimensions(self, model_id: int) -> list[dict[str, Any]]:
        return self._get_list(f"/api/semantic/dimension/getDimensionList/{model_id}")

    def create_dimension(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/dimension/createDimension", payload)

    def update_dimension(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/dimension/updateDimension", payload)

    def delete_dimension(self, dimension_id: int) -> None:
        self._delete(f"/api/semantic/dimension/deleteDimension/{dimension_id}")

    def list_metrics(self, model_id: int) -> list[dict[str, Any]]:
        return self._get_list(f"/api/semantic/metric/getMetricList/{model_id}")

    def create_metric_req(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/metric/createMetric", payload)

    def update_metric(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/metric/updateMetric", payload)

    def delete_metric(self, metric_id: int) -> None:
        self._delete(f"/api/semantic/metric/deleteMetric/{metric_id}")

    def list_datasets(self, domain_id: int) -> list[dict[str, Any]]:
        return self._get_list(
            "/api/semantic/dataSet/getDataSetList",
            params={"domainId": domain_id},
        )

    def create_dataset(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/dataSet", payload)

    def update_dataset(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("/api/semantic/dataSet", payload)

    def delete_dataset(self, dataset_id: int) -> None:
        self._delete(f"/api/semantic/dataSet/{dataset_id}")

    def list_model_relas(self, domain_id: int) -> list[dict[str, Any]]:
        return self._get_list(
            "/api/semantic/modelRela/list",
            params={"domainId": domain_id},
        )

    def create_model_rela(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/api/semantic/modelRela", payload)

    def update_model_rela(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("/api/semantic/modelRela", payload)

    def delete_model_rela(self, rela_id: int) -> None:
        self._delete(f"/api/semantic/modelRela/{rela_id}")

    def list_databases(self) -> list[dict[str, Any]]:
        return self._get_list("/api/semantic/database/getDatabaseList")

    def create_or_update_database(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = dict(payload)
        password = data.get("password")
        encrypted_password_len = 0
        if isinstance(password, str) and password:
            encrypted = encrypt_database_password(password, hex_key=self._db_hex_key)
            encrypted_password_len = len(encrypted)
            data["password"] = encrypted
        try:
            return self._post("/api/semantic/database/createOrUpdateDatabase", data)
        except RuntimeError as exc:
            message = str(exc)
            if "value too long for type character varying(255)" not in message:
                raise

            max_len = 255
            lengths: dict[str, int] = {}
            for key in ("name", "description", "type", "url", "host", "port", "database", "schema", "username"):
                value = data.get(key)
                if isinstance(value, str):
                    lengths[key] = len(value)
            raw_password_len = len(password) if isinstance(password, str) else 0

            config_fields = {
                k: v
                for k, v in data.items()
                if k not in ("id", "name", "description", "type", "databaseType")
                and v not in ("", None)
            }
            if "password" in config_fields and encrypted_password_len:
                config_fields["password"] = "x" * encrypted_password_len
            config_len = len(json.dumps(config_fields, ensure_ascii=False, separators=(",", ":")))
            too_long = {k: v for k, v in lengths.items() if v > max_len}
            summary = {
                "max_len": max_len,
                "too_long": too_long,
                "lengths": lengths,
                "raw_password_len": raw_password_len,
                "encrypted_password_len": encrypted_password_len,
                "config_json_len": config_len,
            }
            raise RuntimeError(
                f"{message}\nSupersonic Database payload length summary: {json.dumps(summary, ensure_ascii=False)}"
            ) from exc

    def delete_database(self, database_id: int) -> None:
        self._delete(f"/api/semantic/database/{database_id}")

    def list_agents(self) -> list[dict[str, Any]]:
        """获取 Supersonic Chat Agent 列表。"""

        return self._get_list("/api/chat/agent/getAgentList")

    def create_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        """创建 Chat Agent。"""

        return self._post("/api/chat/agent", payload)

    def update_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        """更新 Chat Agent。"""

        return self._request("PUT", "/api/chat/agent", payload)

    def query_query_rules(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """查询 QueryRule 列表。"""

        data = self._post("/api/semantic/query/rule/query", payload)
        return _extract_list(data)

    def update_query_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        """更新 QueryRule。"""

        return self._post("/api/semantic/query/rule/update", payload)

    def list_terms(self) -> list[dict[str, Any]]:
        """获取术语（Term）列表。"""

        return self._get_list("/api/semantic/term")

    def save_or_update_term(self, payload: dict[str, Any]) -> bool:
        """保存或更新术语（Term）。"""

        value = self._post("/api/semantic/term/saveOrUpdate", payload)
        return bool(value)

    def list_canvases(self, domain_id: int) -> list[dict[str, Any]]:
        """获取 Canvas 列表。"""

        return self._get_list(f"/api/semantic/viewInfo/getViewInfoList/{domain_id}")

    def create_or_update_canvas(self, payload: dict[str, Any]) -> dict[str, Any]:
        """创建或更新 Canvas。"""

        return self._post("/api/semantic/viewInfo/createOrUpdateViewInfo", payload)

    def query_tag_objects(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """查询 TagObject 列表。"""

        data = self._post("/api/semantic/tagObject/query", payload)
        return _extract_list(data)

    def update_tag_object(self, payload: dict[str, Any]) -> dict[str, Any]:
        """更新 TagObject。"""

        return self._post("/api/semantic/tagObject/update", payload)

    def query_superset_datasets(self, payload: dict[str, Any]) -> dict[str, Any]:
        """查询 Superset 数据集映射列表（Supersonic 内部维护）。"""

        data = self._post("/api/semantic/superset/datasets/query", payload)
        return data if isinstance(data, dict) else {}

    def delete_superset_dataset(self, item_id: int) -> None:
        """删除 Superset 数据集映射条目。"""

        self._delete(f"/api/semantic/superset/datasets/{item_id}")

    def sync_superset_datasets(self) -> dict[str, Any]:
        """触发 Superset 数据集同步。"""

        data = self._post("/api/semantic/superset/sync/datasets", None)
        return data if isinstance(data, dict) else {}

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        with_auth: bool = True,
        params: dict[str, Any] | None = None,
    ) -> Any:
        headers = dict(self._headers)
        if with_auth and self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        response = self._client.request(method, path, json=payload, headers=headers, params=params)
        response.raise_for_status()
        if not response.content:
            return None
        data = response.json()
        if isinstance(data, dict) and "code" in data:
            code = data.get("code")
            if code not in (200, 0, "200", "0"):
                msg = data.get("msg") or "Supersonic API error"
                raise RuntimeError(f"{msg} (code={code})")
            return data.get("data")
        if isinstance(data, dict) and "data" in data:
            return data.get("data")
        return data

    def _get_list(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        data = self._request("GET", path, params=params)
        return _extract_list(data)

    def _post(self, path: str, payload: dict[str, Any] | None, with_auth: bool = True) -> Any:
        return self._request("POST", path, payload, with_auth=with_auth)

    def _put(self, path: str, payload: dict[str, Any]) -> Any:
        return self._request("PUT", path, payload, with_auth=True)

    def _delete(self, path: str) -> Any:
        return self._request("DELETE", path, None, with_auth=True)


def _extract_list(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        if "list" in data:
            return _extract_list(data.get("list"))
        if "data" in data:
            return _extract_list(data.get("data"))
        for key in ("items", "records"):
            if key in data:
                return _extract_list(data.get(key))
    return []
