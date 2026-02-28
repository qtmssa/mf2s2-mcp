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
        dbt_target: str | None = None,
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
        self._dbt_target = dbt_target or ""
        self._db_hex_key = db_hex_key
        self._client = httpx.Client(base_url=self._base_url, headers=self._headers, timeout=timeout_s)

    @property
    def dbt_target(self) -> str:
        return self._dbt_target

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
        if isinstance(password, str) and password:
            data["password"] = encrypt_database_password(password, hex_key=self._db_hex_key)
        return self._post("/api/semantic/database/createOrUpdateDatabase", data)

    def delete_database(self, database_id: int) -> None:
        self._delete(f"/api/semantic/database/{database_id}")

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
