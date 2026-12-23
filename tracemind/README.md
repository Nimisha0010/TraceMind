# TraceMind 2.0
Local full-stack infrastructure intelligence lab. FastAPI, SQLite, NumPy, scikit-learn, NetworkX and a responsive browser dashboard. No external API keys needed.

## Start (Python 3.11 or 3.12)
Windows PowerShell:
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Linux/macOS: replace activation with `source .venv/bin/activate`.
Open http://127.0.0.1:8000. Swagger: http://127.0.0.1:8000/docs.
Alternatively `docker compose up --build` (Docker Desktop required).

## Demo workflow
1. Sign in as alice / operator-demo-2026.
2. Inject connection leak, cache outage or slow payment.
3. Inspect graph, root ranking, telemetry, trend projection and investigation.
4. Select a service and capacity multiplier for what-if simulation.
5. Propose a simulated fix. Switch account to bob / approver-demo-2026 and approve.
6. Verify healthy readings, resolved incident and audit history. Previous readings remain until a new demo is loaded.

## API ingestion
Login with POST /api/v1/login using JSON username/password. Use returned token in Authorization: Bearer TOKEN. POST /api/v1/telemetry with JSON e.g. `{"service":"postgres","latency_ms":180,"error_rate":0.1,"saturation":0.95}`. Operator role required. Known services are fixed. Ingestion switches to external mode (mixed with initial demo baseline); simulated remediation is blocked in external mode. Demo injection replaces current telemetry, not incident/audit history.

## Architecture and limits
Browser -> FastAPI -> SQLite + analysis engine. Persistent users, hashed bearer sessions, telemetry, incidents and actions. PBKDF2 password hashing; operator and approver roles; revision-bound approvals. Set TRACEMIND_OPERATOR_PASSWORD and TRACEMIND_APPROVER_PASSWORD before first login to override demo passwords; existing accounts are not changed by environment variables. Keep local only: no TLS, rate limiting, account management or server-side logout. Sessions expire after eight hours. Single worker recommended. SQLite path controlled by TRACEMIND_DB. Do not reuse production telemetry in this demo database.

Isolation Forest and z-score use first 25 retained samples as baseline; sustained anomalies require three consecutive flags. Root ranking is heuristic, not causal proof. Risk projection extrapolates saturation ten samples ahead, not a calibrated prediction. M/M/1 simulation assumes a single queue and 100 requests/s capacity. Investigation is deterministic and evidence-based, not an LLM. Remediation appends synthetic healthy observations to affected services; no actual infrastructure is modified. Fixed topology, polling rather than streaming, no real microservices, OpenTelemetry, PostgreSQL or Kubernetes. External ingestion has no source timestamps or independent baseline calibration. Not production-ready.

## Files
main.py: API, persistence, authentication, orchestration; engine.py: ML and graph logic; investigate.py: evidence; store.py: legacy storage helpers retained for original tests; static/index.html: dashboard; test_*.py: tests; Dockerfile and compose.yaml: local container deployment.
