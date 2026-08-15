# Deployment Test Notes

Test date: 2026-08-16

## Test Environment

| Item | Result |
| --- | --- |
| OS | Windows |
| Python | 3.12.4 |
| Node.js | 22.22.0 |
| Corepack | 0.34.0 |
| pnpm | 10.26.2 via `corepack pnpm` |
| ffmpeg | 8.0 |
| Docker | Not installed on the test machine |
| make | Not installed on the test machine |

## Verified

| Check | Result |
| --- | --- |
| `.\setup.ps1 -SkipFrontend` | Passed |
| `.\setup.ps1` | Passed |
| Backend dependency install with `uv sync --frozen` | Passed |
| Frontend dependency install with `corepack pnpm install --frozen-lockfile` | Passed |
| Backend import: `import app.gateway.app` | Passed |
| Backend health endpoint `/health` | Passed, returned `{"status":"healthy","service":"deer-flow-gateway"}` |
| Frontend typecheck: `corepack pnpm typecheck` | Passed |
| Frontend dev server smoke test | Passed |

## Not Verified

| Item | Reason |
| --- | --- |
| Docker Compose deployment | Docker is not installed on the test machine |
| Real model/tool calls | Requires user-provided LLM, ToApis, and FastGPT credentials |

## Notes

- The default copied `config.yaml` has no real model configured, so backend startup logs warn that models must be configured. This is expected for an open-source package.
- The tested setup generated local `.env`, `config.yaml`, `.venv`, `node_modules`, `.next`, and cache files. They were removed after testing so the open-source directory remains clean.
