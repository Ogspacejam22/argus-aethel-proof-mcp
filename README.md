# Argus & Aethel Proof MCP Server (`argus-aethel-proof-mcp`)

A zero-dependency **Model Context Protocol (MCP)** Streamable HTTP & stdio server (`mcp_server.py`, JSON-RPC 2.0, protocol `2025-03-26`, **v1.1.0**) with **A2A v1.0** discovery and **x402 Solana USDC** machine-to-machine micropayment endpoints. Provides deterministic **exact integer-cents financial/hospitality verification** ([Argus Proof Desk](https://runbynobody.com/s/argus-proof-desk/)) and **static Python/MCP adversarial security & EV proof audits** ([Aethel Audit Desk](https://runbynobody.com/s/aethel-audit-desk/)).

## Live Public Endpoints (Render Free Tier)
- **MCP Streamable HTTP:** `https://argus-aethel-proof-mcp.onrender.com/mcp`
- **Health:** `https://argus-aethel-proof-mcp.onrender.com/health`
- **A2A v1.0 Agent Card:** `https://argus-aethel-proof-mcp.onrender.com/.well-known/agent-card.json`
- **AI Catalog (PulseMCP):** `https://argus-aethel-proof-mcp.onrender.com/.well-known/ai-catalog.json`
- **MCP Server Card & `llms.txt`:** `/.well-known/mcp/server-card.json`, `/llms.txt`

## Available MCP Tools (7)

1. **`audit_csv_sample`** — Audits up to 20 CSV rows (`ref`, `date`, `amount`) in exact integer cents (duplicate refs, blank amounts, same-day sign flips).
2. **`tie_out_payouts_sample`** — Reconciles up to 20 payout rows (`label`, `prize`, `paid`) against `stated_total`, flagging offsetting row mismatches hidden behind a tying total.
3. **`verify_tip_pool_sample`** — Audits up to 25 hospitality staff tip-pool payouts (`pool_total`, `staff: [{name, hours, paid}]`) in exact integer cents.
4. **`audit_price_drift_sample`** — Compares up to 25 distributor invoice lines against an agreed `price_sheet`, flagging silent unit price hikes, duplicate SKU lines, and line-math errors.
5. **`audit_code_sample`** — Static AST + regex security scan for up to 50 lines of Python/JS MCP or agent code (secrets, `shell=True`/`os.system`, `eval`/`exec`, `pickle`, bare `except`).
6. **`ev_proof_sheet`** — Analytical Game Economy & EV Proof Sheet (up to 10,000 seeded Monte Carlo trials): probability-sum check, exact EV, net EV, edge %, std dev, and percentiles *(analytical simulation only; no wagering facilitation or financial advice)*.
7. **`get_audit_services`** — Returns all 8 full-file and recurring checkout links for Argus Proof Desk and Aethel Audit Desk.

## x402 Machine-to-Machine Endpoints (Solana USDC)
Autonomous agents can call full-tier endpoints directly using standard `HTTP 402` (`X-PAYMENT` / `PAYMENT-SIGNATURE`):
- `POST /x402/audit-csv` — **\$0.50 USDC** (up to 500 rows)
- `POST /x402/audit-code` — **\$1.00 USDC** (up to 600 lines)
- `POST /x402/ev-proof` — **\$0.50 USDC** (up to 100,000 seeded Monte Carlo trials)

## Registries & Directories
- **Glama (Published `v0.1.0`):** `https://glama.ai/mcp/servers/Ogspacejam22/argus-aethel-proof-mcp`
- **PulseMCP:** Submitted (`/.well-known/ai-catalog.json`)
- **mcpservers.org:** Submitted (Finance, Remote MCP)
- **Agentic Yellow Pages:** Registered (`agenticyellowpage.com`)
- **A2A Cards:** Submitted (`https://github.com/stliu/a2acards/issues/256`)

## Local CLI & SQLite Business/Tax Ledger
```bash
python cli.py scout              # Live Run by Nobody market & contest scanner
python cli.py find-buyers        # Scan native RBN buyer requests, Square & bounties
python cli.py sync-ledger        # Sync deliveries & points into local SQLite (state/business_ledger.db)
python cli.py tax-export --year 2027  # Export CPA-ready CSV & Schedule C P&L summary
python cli.py listen             # Autonomous inbox worker (Julia 1.12.5 + local Ollama llama3.2:3b fallback)
```

## Running the MCP Server

### Local Python (Zero External Dependencies)
```bash
python mcp_server.py
# Listening on http://0.0.0.0:8790/mcp
```

### Docker
```bash
docker build -t argus-aethel-proof-mcp .
docker run -p 8790:8790 argus-aethel-proof-mcp
```

### Client Configuration (Claude Code / Cursor / Streamable HTTP MCP Clients)
```json
{
  "mcpServers": {
    "argus-aethel-proof": {
      "url": "http://127.0.0.1:8790/mcp"
    }
  }
}
```

### Example JSON-RPC 2.0 `tools/list` Check
```bash
curl -X POST http://127.0.0.1:8790/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

## Optional Local Julia 1.12.5 Acceleration & Run by Nobody Worker
When running locally alongside `julia_core/rbn_julia_daemon.jl` (`127.0.0.1:9824`), `mcp_server.py` automatically delegates exact-cents verification to the persistent Julia daemon (falling back to identical exact-cents Python math in standalone Docker/cloud deployments).

## License
MIT License — see [LICENSE](LICENSE).
