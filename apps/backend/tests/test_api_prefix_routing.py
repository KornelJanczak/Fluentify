from fastapi.testclient import TestClient

from app.main import app


def test_routes_work_with_and_without_api_prefix() -> None:
    client = TestClient(app)

    direct = client.get("/health")
    prefixed = client.get("/api/health")

    assert direct.status_code == 200
    assert direct.json() == {"status": "ok"}
    assert prefixed.status_code == 200
    assert prefixed.json() == {"status": "ok"}


def test_api_prefix_preserves_cors_and_404_for_unknown_routes() -> None:
    client = TestClient(app)

    auth_response = client.get("/api/auth/me")
    assert auth_response.status_code == 401

    unknown = client.get(
        "/api/does-not-exist",
        headers={"Origin": "https://english-ai-tutor.vercel.app"},
    )
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Not Found"}
    assert (
        unknown.headers.get("access-control-allow-origin")
        == "https://english-ai-tutor.vercel.app"
    )



def test_strip_prefix_middleware_sets_root_path() -> None:
    from app.main import StripPrefixMiddleware

    seen: list[tuple[str, str]] = []

    async def dummy_app(scope, _receive, send):
        seen.append((scope.get("path", ""), scope.get("root_path", "")))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    client = TestClient(StripPrefixMiddleware(dummy_app, prefix="/api"))
    res = client.get("/api/health")
    assert res.status_code == 200
    assert seen == [("/health", "/api")]
