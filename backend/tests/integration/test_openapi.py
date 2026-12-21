from httpx import AsyncClient


async def test_documentation_endpoints_are_served(client: AsyncClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await client.get(path)).status_code == 200, path


async def test_every_operation_is_documented(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    operations = [(path, method, op) for path, item in spec["paths"].items() for method, op in item.items()]
    assert len(operations) >= 14
    for path, method, op in operations:
        assert op.get("summary"), (method, path)
        if path.startswith("/api/v1/") and "health" not in path:
            assert op.get("description"), (method, path)
            errors = [code for code in op["responses"] if code.startswith("4")]
            assert errors, (method, path)
            for code in errors:
                assert op["responses"][code]["content"]["application/json"]["schema"] == {
                    "$ref": "#/components/schemas/ErrorResponse"
                }, (method, path, code)


async def test_protected_operations_declare_bearer_auth(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    assert spec["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    protected = {
        ("get", "/api/v1/auth/me"),
        ("get", "/api/v1/users/me"),
        ("patch", "/api/v1/users/me"),
        ("post", "/api/v1/users/me/password"),
        ("get", "/api/v1/meetings"),
        ("post", "/api/v1/meetings"),
        ("get", "/api/v1/meetings/stats"),
        ("get", "/api/v1/meetings/{meeting_id}"),
        ("patch", "/api/v1/meetings/{meeting_id}"),
        ("delete", "/api/v1/meetings/{meeting_id}"),
    }
    for method, path in protected:
        op = spec["paths"][path][method]
        assert {"HTTPBearer": []} in op.get("security", []), (method, path)
        assert "401" in op["responses"], (method, path)
    assert "security" not in spec["paths"]["/api/v1/auth/login"]["post"]


async def test_request_examples_are_published(client: AsyncClient) -> None:
    schemas = (await client.get("/openapi.json")).json()["components"]["schemas"]
    for name in ("RegisterRequest", "LoginRequest", "MeetingCreate", "MeetingUpdate", "UserUpdate"):
        assert schemas[name].get("examples"), name
