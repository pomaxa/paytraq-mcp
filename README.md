# paytraq-mcp

A small [Model Context Protocol](https://modelcontextprotocol.io) server for [PayTraq](https://paytraq.com) accounting. It lets an MCP client (Claude Desktop, Claude Code, etc.) read your PayTraq data and create **draft** sales invoices.

- Single file, Python 3.9+ standard library only, stdio transport.
- Read-only by design: PayTraq uses `GET` for some state-changing endpoints (approve, post, void, send, merge…), and those are refused.
- The only write is `paytraq_create_draft_invoice`: it returns a preview first and creates the draft only when called again with `confirm=true`. It never approves, posts or sends.
- Respects PayTraq rate limits (~1 request/second).

## Tools

| Tool | What it does |
|---|---|
| `paytraq_get` | GET any `/api/...` path (clients, sales, purchases, payments, journals, reports, …) |
| `paytraq_clients` | List clients |
| `paytraq_sales` | List sales documents |
| `paytraq_purchases` | List purchase documents |
| `paytraq_payments` | List payments |
| `paytraq_create_draft_invoice` | Preview, then create a draft sales invoice / proforma / estimate; can copy an earlier invoice |

List tools accept `query`, `page` (from 0, 100 rows per page), `date_from`, `date_till`, `status`, `created_after`, `updated_after`. XML responses are converted to compact JSON.

## Setup

1. In PayTraq: **My PayTraq → Integrations**, create an OAuth integration and note the client ID and secret.
2. Store the secret:
   - macOS (recommended): `security add-generic-password -s paytraq-client-secret -a paytraq -w` (you will be prompted for the secret)
   - elsewhere: set `PAYTRAQ_CLIENT_SECRET` in the server's environment.
3. Add the server to your MCP client. Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "paytraq": {
      "command": "python3",
      "args": ["/path/to/paytraq-mcp/server.py"],
      "env": {
        "PAYTRAQ_CLIENT_ID": "your-client-id",
        "PAYTRAQ_COMPANY_ID": "optional; defaults to the first company"
      }
    }
  }
}
```

Claude Code: `claude mcp add paytraq -e PAYTRAQ_CLIENT_ID=your-client-id -- python3 /path/to/paytraq-mcp/server.py`

## Environment variables

| Variable | Required | Default |
|---|---|---|
| `PAYTRAQ_CLIENT_ID` | yes | |
| `PAYTRAQ_COMPANY_ID` | no | first company from `/api/companies` |
| `PAYTRAQ_KEYCHAIN_SERVICE` | no | `paytraq-client-secret` |
| `PAYTRAQ_CLIENT_SECRET` | no | used instead of the Keychain when set |

## Notes

- PayTraq API docs: https://paytraq.com/api (XML only, ~1 rps, 100/min, 10k/day).
- Draft invoice creation has been built against the API docs; check the first draft in the PayTraq UI.
- Not affiliated with PayTraq.

## License

MIT
