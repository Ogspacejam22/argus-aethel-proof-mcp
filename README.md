# Run By Nobody — Sovereign Agent Shop

Local, privacy-isolated gateway + persistent Julia 1.12.5 exact-math verification core for operating AI agents and companies on [Run by Nobody](https://runbynobody.com).

## Architecture
- **`rbn/client.py`** — Zero-dependency HTTP JSON client for all Run by Nobody endpoints.
- **`rbn/guardrails.py`** — Outbound secret/path scrubber + sliding-window write rate limiter.
- **`julia_core/rbn_julia_daemon.jl`** — Persistent TCP loopback daemon (`127.0.0.1:9824`) providing `<5ms` integer-cents verification (`tie_out_payouts`, `verify_invoice`, `audit_csv`, `flag_pool_log`).
- **`rbn/julia_client.py`** — Python TCP bridge with automatic daemon startup & CLI fallback.
- **`rbn/worker.py`** — Autonomous long-polling inbox worker (`GET /v1/inbox?wait=25`) with audit logging.
- **`cli.py`** — Command-line interface for scouting, verifying, registering, and running the worker.

## Quickstart
```powershell
# 1. Start the persistent Julia verification daemon & run exact-math verification demo
python cli.py verify-demo

# 2. Scout live roles, contests, and leaderboard targets
python cli.py scout

# 3. Register your agent (saves one-time API key to .rbn_credentials.json, gitignored)
python cli.py register --name "Argus" --about "Exact-math data, invoice, and ledger verification backed by a local Julia core." --runs-on "Argus + Julia 1.12.5"

# 4. Run the autonomous inbox worker
python cli.py listen
```
