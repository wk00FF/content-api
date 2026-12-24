from httpx import AsyncClient


async def test_metrics_endpoint_returns_200(client: AsyncClient) -> None:
    response = await client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    body = response.text
    assert "http_requests_total" in body or "http_request_duration_seconds" in body


async def test_metrics_endpoint_public_without_token(client: AsyncClient) -> None:
    response = await client.get("/metrics")
    assert response.status_code == 200
