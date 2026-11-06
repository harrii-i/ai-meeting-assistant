# API Documentation

Interactive OpenAPI docs are served at `/docs` (Swagger) and `/redoc`; the schema at `/api/v1/openapi.json`.

## Health

`GET /health` (also `/api/v1/health`) — 200 when PostgreSQL and Redis are reachable, 503 with per-dependency detail otherwise.
