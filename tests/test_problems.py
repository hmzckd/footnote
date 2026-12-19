from httpx2 import AsyncClient


async def test_an_unknown_route_answers_with_problem_details(client: AsyncClient) -> None:
    response = await client.get("/nothing-here")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "No route matches GET /nothing-here.",
        "code": "route_not_found",
    }


async def test_the_admin_api_is_closed_without_an_admin_key(client: AsyncClient) -> None:
    response = await client.post(
        "/collections", json={"name": "docs"}, headers={"authorization": "Bearer anything"}
    )

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "admin_api_disabled"
