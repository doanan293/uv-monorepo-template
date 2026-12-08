# Engineering Guide

Rules for every service. Names like `Entity`, `<subdomain>` and `<other-service>` are
placeholders; the sample services follow these rules but nothing here depends on them.
Every rule ends with the check that enforces it; `[review]` means a person decides.

## Reuse before writing

Do not reinvent what already exists. In this order, take:

- What the repo already has: a dependency, a port and its adapter, a helper in `shared`
  [review]
- Then the language or framework's own feature (stdlib, FastAPI, pydantic, pydantic-settings)
  [review]
- Then a popular library: ≥ 5,000 GitHub stars or ≥ 100,000 weekly downloads, a release in
  the last 12 months, a licence compatible with the project [review]
- Only then, your own code; validation with pydantic, HTTP with httpx, retries and time
  handling with established libraries, never hand-rolled [review]

## Layers

Clean Architecture (ports and adapters): dependencies point inward, toward `domain`.

```
api | worker | scripts ──► application | infra ──► domain ──► shared
```

```
services/<service-name>/
├── pyproject.toml        # dependencies, ruff/pytest/pyrefly config
├── scripts/              # operations (migrate, seed, ...): wire for themselves
├── src/<service_name>/
│   ├── api/              # HTTP entry layer (FastAPI) — or worker/ for a background worker
│   ├── application/<feature>/
│   ├── domain/<subdomain>/
│   ├── infra/<adapter>/
│   ├── shared/
│   └── main.py           # starts the server or the worker loop
└── tests/                # mirrors src/<service_name>/; test doubles in tests/fakes.py
```

| Layer | Contains | May import | Check |
|---|---|---|---|
| `domain` | Entities, business rules, ports (`Protocol`), domain errors | `shared`, stdlib, pure libraries (`pydantic`) | [import-linter] |
| `application` | Use cases that orchestrate `domain` through ports | `domain`, `shared` | [import-linter] |
| `infra` | Adapters implementing ports: DB, HTTP, files, LLM | `domain`, `shared`, drivers, SDKs | [import-linter] |
| `api` | Routers, request/response schemas, error → HTTP mapping | `application`, `shared`; `infra` only in `api/dependencies.py` | [import-linter] |
| `worker` | Run loop and scheduling | `application`, `shared`; `infra` only in `worker/runner.py` | [import-linter] |
| `scripts` | One-off operations | wire for themselves | [review] |
| `shared` | Settings, base exceptions, constants | nothing from other layers | [import-linter] |

## Rules

- **Composition root**: `api/dependencies.py` (or `worker/runner.py`) is the only place
  that builds `infra` adapters; use cases receive ports through their constructor
  [import-linter]
- The only `ignore_imports` entry is that composition root; fix a broken contract by fixing
  the import, never by loosening it [test_architecture]
- `domain` does no I/O (network, DB, disk, processes) [import-linter]; `infra` holds no
  business rules [review]
- No CLI in the package: operations are `scripts/*.py` [review]
- Async end to end; no blocking I/O on an async path [ruff ASYNC]
- Check permissions in `application`, not only in the UI [review]
- **Classes where there is state or a dependency**: each use case is a class with an
  `execute` method, and each adapter is a class implementing a port; both receive their
  dependencies through the constructor. Module-level functions are for pure, stateless logic
  (domain rules, small helpers) and the thin route or worker entry points [review]
- **No module-level state** in `domain`, `application` or `infra`: no global client,
  connection, cache or registry. A module-level value is a named `UPPER_CASE` constant, a
  type alias or a logger (checked by each service's `tests/test_architecture.py`); shared
  adapters are built in the composition root [test_architecture]
- **No hard-coded configuration or rules in logic**: values that differ per deployment (URLs,
  keys, limits an operator tunes) live in settings; business constraints (limits, allowed
  values) are named constants or policies in `domain`, defined once; no magic numbers or
  literal lists inside conditions and loops [ruff PLR2004]
- **Errors**: domain errors subclass `shared.exceptions` (`NotFoundError`,
  `InvalidInputError`, `ServiceUnavailableError`), each with a `code`; `api/errors.py` maps
  the base classes to `404` / `422` / `503` problem+json, and also FastAPI's own validation
  and routing errors [test_errors]
- **Same layer**: modules in one layer do not import each other's services
  (`application/<A>` ↛ `application/<B>`, `infra/<A>` ↛ `infra/<B>`); share rules via
  `domain`, cross-layer helpers via `shared` [import-linter]
- **Between services**: never import another service's package; call it over HTTP
  through a port in your `domain` and an adapter in your `infra`
  (`infra/<other_service>_http/`). The port declares only the operations you need.
  The adapter turns transport errors and unexpected statuses into a
  `ServiceUnavailableError` subclass. The base URL comes from settings
  (`<SERVICE_NAME>_<OTHER_SERVICE>_URL`) [review]

```python
# domain/<subdomain>/repository.py — port
class EntityRepository(Protocol):
    def get(self, entity_id: UUID) -> Entity | None: ...


# application/<feature>/get_entity.py — use case depends on the port
class GetEntity:
    def __init__(self, repository: EntityRepository) -> None: ...
    def execute(self, entity_id: UUID) -> Entity: ...  # raises EntityNotFoundError


# api/dependencies.py — composition root builds the adapter
@lru_cache
def get_entity_repository() -> InMemoryEntityRepository:
    return InMemoryEntityRepository()


# api/routers/entities.py — route maps the result to a response schema
@router.get("/{entity_id}")
def get_entity(
    entity_id: UUID, use_case: Annotated[GetEntity, Depends(get_get_entity)]
) -> EntityResponse:
    return EntityResponse.model_validate(use_case.execute(entity_id))
```

## Code

- Python 3.12, type hints on every signature (pyrefly), Google-style docstrings on public
  functions, methods and classes (tests exempt) [pyrefly, ruff D]
- Naming (PEP 8): classes are nouns (`PaymentProcessor`); functions are verbs
  (`send_email`); booleans start with `is_`/`has_`/`can_`; `@property` is a noun;
  modules are nouns (`user_service.py`), entry-point scripts are verbs (`run_server.py`) [review]
- Functions: aim for 15–20 lines; ruff enforces complexity ≤ 10 (`C901`) and
  ≤ 40 statements [ruff C901, ruff PLR0915]
- Tools: ruff (`ruff.toml`: pycodestyle, pyflakes, isort, bugbear, comprehensions, pyupgrade,
  simplify, ruff rules, complexity, docstrings, function size, magic values, async, security,
  unused arguments, blind excepts, boolean flags, commented-out code, print, naive datetimes,
  pathlib, returns, performance) and pyrefly (every parameter, return, lambda, container and
  type argument typed; `@override` on overrides). Tests skip only what pytest requires:
  docstrings, `assert`, literal expected values and fake fixture passwords [review]
- No `# noqa`, `# type: ignore`, `# pyrefly: ignore`, no disabled rules: fix the code; a type
  stub fixes a library's typing [review]

## Tests

- Coverage ≥ 80% per service; unit tests for all `domain` and `application` logic
  [CI coverage]
- Replace ports with fakes from `tests/fakes.py` instead of mocking libraries; no real
  database or network. HTTP adapters are tested with `httpx2.MockTransport`; API
  routes with `TestClient` and `app.dependency_overrides` [review]
- Tests that need a real database or network are marked `integration` and skipped by
  default [review]
- Names: `test_*.py` files, `test_<behavior>` functions; set settings in tests with
  `monkeypatch.setenv` [review]

## API

- REST + JSON under `/api/v1/` (except `/health`) [review]
- Status codes: `201` created, `404` not found, `422` invalid input, `503` a dependency
  is down; business errors are `application/problem+json` with a `code`
  (`{"type", "title", "status", "detail", "code"}`) [test_errors]
- Document each endpoint with a route docstring, a request-schema example and its
  error statuses in `responses=` (published at `/docs`) [review]

## Configuration and Docker

- Settings use `pydantic-settings` with a unique prefix per service
  (`<SERVICE_NAME>_`); every variable is documented in `.env.example` [review]
- Secrets and per-deployment values live in `.env`; values equal everywhere live in a
  committed `settings.yaml`, never a secret; priority: init > environment > `.env` >
  `settings.yaml` > defaults [review]
- Secrets only in `.env`, never in the repository [gitleaks]
- Every service builds from `devops/Dockerfile` with build arg
  `SERVICE=<service-name>` (directory = package = console-script name) [CI]
- In `docker-compose.yml`, reuse the `*service-defaults` and `*http-healthcheck`
  anchors; HTTP services listen on `8000` inside the container; services reach each
  other by service name (`http://<other-service>:8000`) [review]
