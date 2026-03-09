from __future__ import annotations

import os
from typing import Any

import pg8000


def _env(name: str, default: str) -> str:
    value = os.getenv(name, "").strip()
    return value or default


def _quote_ident(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _quote_qualified(schema: str, table: str) -> str:
    return f"{_quote_ident(schema)}.{_quote_ident(table)}"


def main() -> None:
    host = _env("S2_DB_HOST", "10.0.12.252")
    port = int(_env("S2_DB_PORT", "5439"))
    database = _env("S2_DB_DATABASE", "supersonic")
    user = _env("S2_DB_USER", "supersonic")
    password = _env("S2_DB_PASSWORD", "")

    if not password:
        raise RuntimeError("缺少环境变量 S2_DB_PASSWORD（为空）")

    conn = pg8000.connect(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
        timeout=8,
    )
    cur = conn.cursor()

    cur.execute(
        "select table_schema, table_name "
        "from information_schema.tables "
        "where table_schema not in ('pg_catalog','information_schema') "
        "and table_type='BASE TABLE' "
        "order by table_schema, table_name"
    )
    tables: list[tuple[str, str]] = [(str(s), str(t)) for (s, t) in cur.fetchall()]

    candidates: list[dict[str, Any]] = []
    for schema, table in tables:
        table_lower = table.lower()
        if "model" not in table_lower:
            continue

        cur.execute(
            "select column_name, data_type, udt_name "
            "from information_schema.columns "
            "where table_schema=%s and table_name=%s",
            (schema, table),
        )
        cols = [(str(c), str(t).lower(), str(u).lower()) for (c, t, u) in cur.fetchall()]
        col_map = {name.lower(): (data_type, udt) for (name, data_type, udt) in cols}
        if "id" not in col_map:
            continue

        # Heuristic: likely semantic model table has bizName/biz_name and name.
        has_biz = ("bizname" in col_map) or ("biz_name" in col_map)
        has_name = "name" in col_map
        if not (has_biz and has_name):
            # keep some strong hints anyway
            if "semantic" not in table_lower and not table_lower.endswith("model"):
                continue

        candidates.append(
            {
                "schema": schema,
                "table": table,
                "id_type": col_map["id"][0],
                "id_udt": col_map["id"][1],
                "has_biz": has_biz,
                "has_name": has_name,
            }
        )

    print("candidate_table_count", len(candidates))
    for item in candidates[:20]:
        print(
            "candidate",
            f"{item['schema']}.{item['table']}",
            "id_type",
            item["id_type"],
            "udt",
            item["id_udt"],
        )

    # underscore in id textual form
    hits: list[dict[str, Any]] = []
    for item in candidates:
        qualified = _quote_qualified(item["schema"], item["table"])
        try:
            cur.execute(
                f"select count(*) from {qualified} "
                "where cast(id as text) like '%\\_%' escape '\\'"
            )
            count = int(cur.fetchone()[0])
        except Exception:
            continue
        if count > 0:
            hits.append({**item, "count": count})

    print("tables_with_id_containing_underscore", len(hits))
    for item in hits[:20]:
        qualified = _quote_qualified(item["schema"], item["table"])
        print(
            "hit",
            f"{item['schema']}.{item['table']}",
            "count",
            item["count"],
            "id_type",
            item["id_type"],
            "udt",
            item["id_udt"],
        )
        cur.execute(
            f"select cast(id as text) from {qualified} "
            "where cast(id as text) like '%\\_%' escape '\\' "
            "limit 10"
        )
        sample = [row[0] for row in cur.fetchall()]
        print(" sample_ids", sample)

    conn.close()


if __name__ == "__main__":
    main()

