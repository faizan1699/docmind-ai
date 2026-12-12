"""GraphQL endpoint behaviour."""

from __future__ import annotations

from httpx import AsyncClient

SERVICE_INFO_QUERY = """
query ServiceInfo {
  serviceInfo {
    name
    version
    environment
    apiStyle
  }
}
"""

HEALTH_QUERY = """
query Health {
  health {
    status
    version
    checks {
      name
      healthy
      latencyMs
    }
  }
}
"""


async def test_service_info_query(client: AsyncClient) -> None:
    response = await client.post("/graphql", json={"query": SERVICE_INFO_QUERY})

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    assert body["data"]["serviceInfo"] == {
        "name": "DocMind AI",
        "version": "0.1.0",
        "environment": "test",
        "apiStyle": "graphql+rest",
    }


async def test_health_query_checks_database(client: AsyncClient) -> None:
    response = await client.post("/graphql", json={"query": HEALTH_QUERY})

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    health = body["data"]["health"]
    assert health["status"] == "ok"
    assert health["checks"][0]["name"] == "database"
    assert health["checks"][0]["healthy"] is True


async def test_unknown_field_returns_graphql_error(client: AsyncClient) -> None:
    response = await client.post("/graphql", json={"query": "{ thisFieldDoesNotExist }"})

    assert response.status_code == 200
    body = response.json()
    assert body["data"] is None
    assert body["errors"]
    assert "thisFieldDoesNotExist" in body["errors"][0]["message"]


async def test_malformed_query_is_rejected_safely(client: AsyncClient) -> None:
    response = await client.post("/graphql", json={"query": "{ health "})

    assert response.status_code == 200
    body = response.json()
    assert body["errors"]
    assert body["errors"][0]["message"] == "Syntax Error: Expected Name, found <EOF>."
