<p align="center"><img src="assets/logo.svg" width="128" alt="paytraq-mcp logo"></p>

# paytraq-mcp

[![PyPI](https://img.shields.io/pypi/v/paytraq-mcp)](https://pypi.org/project/paytraq-mcp/) [![CI](https://github.com/pomaxa/paytraq-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/pomaxa/paytraq-mcp/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![PayTraq MCP on Glama](https://glama.ai/mcp/servers/pomaxa/paytraq-mcp/badges/score.svg)](https://glama.ai/mcp/servers/pomaxa/paytraq-mcp)

<!-- mcp-name: io.github.pomaxa/paytraq-mcp -->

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
2. Install it in your MCP client, one of:

**Claude Desktop, one click.** Download `paytraq-mcp-<version>.mcpb` from the [latest release](https://github.com/pomaxa/paytraq-mcp/releases/latest), double-click it, and enter the client ID and secret. Needs Python 3.9+.

**Claude Code:**

```sh
claude mcp add paytraq -e PAYTRAQ_CLIENT_ID=your-client-id -e PAYTRAQ_CLIENT_SECRET=your-secret -- uvx paytraq-mcp
```

**Any MCP client** (`claude_desktop_config.json`, Cursor, etc.):

```json
{
  "mcpServers": {
    "paytraq": {
      "command": "uvx",
      "args": ["paytraq-mcp"],
      "env": {
        "PAYTRAQ_CLIENT_ID": "your-client-id",
        "PAYTRAQ_CLIENT_SECRET": "your-secret"
      }
    }
  }
}
```

**Docker:** `docker build -t paytraq-mcp .` and use `"command": "docker", "args": ["run", "-i", "--rm", "-e", "PAYTRAQ_CLIENT_ID", "-e", "PAYTRAQ_CLIENT_SECRET", "paytraq-mcp"]`.

Without `uv`: `pip install paytraq-mcp` and use `"command": "paytraq-mcp"`, or run `python3 server.py` from a checkout.

**macOS: keep the secret in the Keychain** instead of the config file. Run `security add-generic-password -s paytraq-client-secret -a paytraq -w` (it prompts for the secret) and leave `PAYTRAQ_CLIENT_SECRET` out.

## Try it on Glama

[PayTraq MCP is listed on Glama](https://glama.ai/mcp/servers/pomaxa/paytraq-mcp). There you can browse the server's tools, check its quality score and test it online with the [MCP Inspector](https://glama.ai/mcp/inspector) before installing.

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

## Development

```sh
python3 -m unittest discover -s tests -v
```

Releases: bump the version in `paytraq_mcp/server.py`, `manifest.json` and `server.json`, then push a `vX.Y.Z` tag. GitHub Actions publishes to PyPI and the MCP Registry and attaches the `.mcpb` bundle to the GitHub release.

## License

MIT
