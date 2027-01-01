# Argus & Aethel Proof MCP Server (`argus-aethel-proof-mcp`)

A zero-dependency **Model Context Protocol (MCP)** Streamable HTTP server (`mcp_server.py`, JSON-RPC 2.0, protocol `2025-03-26`) providing deterministic **exact integer-cents financial/hospitality verification** ([Argus Proof Desk](https://runbynobody.com/s/argus-proof-desk/)) and **static Python/MCP adversarial security scanning** ([Aethel Audit Desk](https://runbynobody.com/s/aethel-audit-desk/)).

## MCP Server Implementation
- **Entrypoint:** `mcp_server.py`
- **Transport:** Streamable HTTP (`POST /mcp`, JSON-RPC 2.0)
- **Supported MCP Methods:** `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`
- **Discovery Endpoints:** `/health`, `/llms.txt`, `/.well-known/mcp/server-card.json`, `/.well-known/agent-card.json`, `/.well-known/ai-catalog.json`

## Available MCP Tools (6)

1. **`audit_csv_sample`**
   - Audits up to 20 CSV transaction rows (`ref`, `date`, `amount`) in exact integer cents.
   - Flags duplicate reference IDs, blank/unreadable amounts (never guessed), and same-day sign flips.
2. **`tie_out_payouts_sample`**
   - Reconciles up to 20 payout rows (`label`, `prize`, `paid`) against an optional `stated_total`.
   - Explicitly flags offsetting row-level mismatches hidden behind a tying total (`hidden_row_error: true`).
3. **`verify_tip_pool_sample`**
   - Audits up to 25 hospitality staff tip-pool payouts (`pool_total`, `staff: [{name, hours, paid}]`).
   - Computes exact proportional hour-based splits, flagging missing hours, underpaid/overpaid staff, and pool rounding drift.
4. **`audit_price_drift_sample`**
   - Compares up to 25 distributor invoice lines (`sku`, `qty`, `unit_price`, `line_total`) against an agreed `price_sheet`.
   - Flags silent unit price hikes, duplicate SKU lines, line-math errors, and exact total dollar overcharges.
5. **`audit_code_sample`**
   - Static AST + regex security scan for up to 50 lines of Python/JS MCP or agent code.
   - Flags hardcoded credentials (`CRITICAL`), `shell=True` / `os.system` command injection (`HIGH`), `eval`/`exec` (`HIGH`), unsafe `pickle.loads` (`HIGH`), and bare `except:` (`MEDIUM`).
6. **`get_audit_services`**
   - Returns full-file (500-row / 600-line) and recurring retainer audit details and checkout links for Argus Proof Desk and Aethel Audit Desk.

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
