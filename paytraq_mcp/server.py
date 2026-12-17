#!/usr/bin/env python3
"""PayTraq MCP server: read-only, plus creating DRAFT sales invoices (stdio, Python stdlib only).

Auth: OAuth 2.1 client_credentials. The client secret is read from the macOS
Keychain (service "paytraq-client-secret"), or from PAYTRAQ_CLIENT_SECRET on
other systems; it is never written to disk or logs.

Env:
  PAYTRAQ_CLIENT_ID   required
  PAYTRAQ_COMPANY_ID  optional (defaults to the first company from /api/companies)
  PAYTRAQ_KEYCHAIN_SERVICE  optional (default "paytraq-client-secret")
  PAYTRAQ_CLIENT_SECRET     optional fallback when the Keychain is not available
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

__version__ = "0.3.0"

BASE = "https://go.paytraq.com"
CLIENT_ID = os.environ.get("PAYTRAQ_CLIENT_ID", "")
COMPANY_ID = os.environ.get("PAYTRAQ_COMPANY_ID", "")
KC_SERVICE = os.environ.get("PAYTRAQ_KEYCHAIN_SERVICE", "paytraq-client-secret")
MAX_CHARS = 60000

# Some PayTraq GET endpoints change data (approve, post, void, send, merge...).
# This server is read-only, so those are refused.
UNSAFE = re.compile(
    r"(approve|post|void|send|merge|offset|process|reconcil|tosalesinvoice|reset|ready)",
    re.I,
)

_token = {"value": None, "exp": 0.0}
_last_call = [0.0]


def log(msg):
    print(f"[paytraq-mcp] {msg}", file=sys.stderr, flush=True)


def keychain_secret():
    env = os.environ.get("PAYTRAQ_CLIENT_SECRET")
    if env:
        return env
    if not os.path.exists("/usr/bin/security"):
        raise RuntimeError("Set PAYTRAQ_CLIENT_SECRET (macOS Keychain not available)")
    r = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", KC_SERVICE, "-w"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"Keychain item '{KC_SERVICE}' not found or access denied")
    return r.stdout.strip()


def get_token(force=False):
    if not force and _token["value"] and time.time() < _token["exp"] - 120:
        return _token["value"]
    if not CLIENT_ID:
        raise RuntimeError("PAYTRAQ_CLIENT_ID is not set")
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": keychain_secret(),
    }).encode()
    req = urllib.request.Request(f"{BASE}/oauth/token", data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    _token["value"] = data["access_token"]
    _token["exp"] = time.time() + float(data.get("expires_in", 3600))
    return _token["value"]


def throttle():
    wait = 1.05 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()


def raw_post(path, xml_body, retry=True):
    headers = {"Authorization": f"Bearer {get_token()}", "Accept": "application/xml",
               "Content-Type": "application/xml", "CompanyID": company_id()}
    throttle()
    req = urllib.request.Request(BASE + path, data=xml_body.encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 401 and retry:
            get_token(force=True)
            return raw_post(path, xml_body, retry=False)
        detail = e.read()[:1000].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code} for {path}: {detail}")


def raw_get(path, params=None, company=True, retry=True):
    if not path.startswith("/api/"):
        path = "/api/" + path.lstrip("/")
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    headers = {"Authorization": f"Bearer {get_token()}", "Accept": "application/xml"}
    if company:
        headers["CompanyID"] = company_id()
    throttle()
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        if e.code == 401 and retry:
            get_token(force=True)
            return raw_get(path, params, company, retry=False)
        detail = e.read()[:1000].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code} for {path}: {detail}")


def company_id():
    global COMPANY_ID
    if not COMPANY_ID:
        body, _ = raw_get("/api/companies", company=False)
        root = ET.fromstring(body)
        cid = root.findtext(".//CompanyID")
        if not cid:
            raise RuntimeError("No company available for this integration")
        COMPANY_ID = cid
    return COMPANY_ID


def xml_to_obj(el):
    children = list(el)
    if not children:
        return (el.text or "").strip()
    out = {}
    for c in children:
        v = xml_to_obj(c)
        if c.tag in out:
            if not isinstance(out[c.tag], list):
                out[c.tag] = [out[c.tag]]
            out[c.tag].append(v)
        else:
            out[c.tag] = v
    return out


def fetch(path, params=None):
    if UNSAFE.search(path.split("?")[0]):
        raise RuntimeError("Refused: this endpoint changes data and this server is read-only.")
    body, ctype = raw_get(path, params)
    if "xml" not in ctype and not body.lstrip().startswith(b"<"):
        return f"Non-XML response ({ctype}, {len(body)} bytes); not shown."
    try:
        root = ET.fromstring(body)
        text = json.dumps({root.tag: xml_to_obj(root)}, ensure_ascii=False, separators=(",", ":"))
    except ET.ParseError:
        text = body.decode("utf-8", "replace")
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n...[truncated; use filters or paging]"
    return text


def list_tool(endpoint):
    def run(a):
        p = {k: a.get(k) for k in ("query", "page", "date_from", "date_till", "status",
                                     "created_after", "updated_after")}
        return fetch(endpoint, p)
    return run


LIST_PROPS = {
    "query": {"type": "string", "description": "Free-text search"},
    "page": {"type": "integer", "description": "Page from 0; 100 records per page"},
    "date_from": {"type": "string", "description": "YYYY-MM-DD"},
    "date_till": {"type": "string", "description": "YYYY-MM-DD"},
    "status": {"type": "string", "description": "Document status filter, e.g. draft, approved, paid"},
    "created_after": {"type": "string", "description": "UTC YYYY-MM-DDTHH:MM:SSZ"},
    "updated_after": {"type": "string", "description": "UTC YYYY-MM-DDTHH:MM:SSZ"},
}

ENDPOINTS_HELP = (
    "Read-only GET to any PayTraq API path. Useful paths: /api/companyDetails, /api/clients, "
    "/api/client/{ClientID}, /api/client/outstanding/{ClientID}, /api/suppliers, /api/employees, "
    "/api/sales, /api/sale/{DocumentID}, /api/purchases, /api/purchase/{DocumentID}, /api/payments, "
    "/api/payment/{DocumentID}, /api/expenseClaims, /api/payrolls, /api/products, /api/services, "
    "/api/accounts, /api/journals, /api/journal/{JournalID}, /api/bankAccounts, "
    "/api/bank/statement/transactions/{BankAccountID}, /api/money/transactions/{MoneyAccountID}, "
    "/api/partnerBalances, /api/partnerStatement/{BusinessPartnerID}, /api/profitLoss, "
    "/api/balanceSheet, /api/trialBalance, /api/taxKeyReport, /api/incomeByClients, "
    "/api/expensesBySuppliers, /api/businessSnapshot, /api/currencies, /api/taxKeys. "
    "Common params: query, page (from 0), date_from, date_till (YYYY-MM-DD), status, "
    "created_after, updated_after. Endpoints that approve/post/void/send/merge are refused."
)

TOOLS = {
    "paytraq_get": {
        "description": ENDPOINTS_HELP,
        "inputSchema": {"type": "object", "properties": {
            "path": {"type": "string", "description": "e.g. /api/sales"},
            "params": {"type": "object", "description": "Query parameters", "additionalProperties": True},
        }, "required": ["path"]},
        "run": lambda a: fetch(a["path"], a.get("params") or {}),
    },
    "paytraq_clients": {
        "description": "List PayTraq clients (customers). Filter with query, paging with page.",
        "inputSchema": {"type": "object", "properties": LIST_PROPS},
        "run": list_tool("/api/clients"),
    },
    "paytraq_sales": {
        "description": "List sales documents (invoices, credit notes, proformas) with filters.",
        "inputSchema": {"type": "object", "properties": LIST_PROPS},
        "run": list_tool("/api/sales"),
    },
    "paytraq_purchases": {
        "description": "List purchase documents (supplier invoices) with filters.",
        "inputSchema": {"type": "object", "properties": LIST_PROPS},
        "run": list_tool("/api/purchases"),
    },
    "paytraq_payments": {
        "description": "List payments (incoming and outgoing) with filters.",
        "inputSchema": {"type": "object", "properties": LIST_PROPS},
        "run": list_tool("/api/payments"),
    },
}


# ---- The only write: create a DRAFT sales document (never approve/post/send) ----
DRAFT_TYPES = {"sales_invoice", "sales_proforma", "sales_estimate"}


def _x(tag, val):
    return f"<{tag}>{escape(str(val))}</{tag}>" if val not in (None, "") else ""


def _ref(outer, inner, val):
    return f"<{outer}>{_x(inner, val)}</{outer}>" if val not in (None, "") else ""


def g(d, *keys):
    for k in keys:
        d = d.get(k, "") if isinstance(d, dict) else ""
    return d if isinstance(d, str) else ""


def _lines_from_doc(doc_id):
    body, _ = raw_get(f"/api/sale/{doc_id}")
    sale = xml_to_obj(ET.fromstring(body))
    h = sale["Header"]
    li = sale.get("LineItems") or {}
    li = li.get("LineItem", []) if isinstance(li, dict) else []
    if isinstance(li, dict):
        li = [li]
    lines = [{"item_id": g(l, "Item", "ItemID"), "description": l.get("Description", ""),
              "qty": l.get("Qty", ""), "price": l.get("Price", ""),
              "account_id": g(l, "Account", "AccountID"), "unit_id": g(l, "Unit", "UnitID"),
              "tax_key_id": g(l, "TaxKey", "TaxKeyID")} for l in li]
    base = {"client_id": g(h, "Document", "Client", "ClientID"),
            "sale_type": h.get("SaleType", ""), "operation": h.get("Operation", ""),
            "currency": h.get("Currency", ""), "include_tax": h.get("IncludeTax", ""),
            "pay_term_days": g(h, "PayTerm", "PayTermDays") if g(h, "PayTerm", "PayTermType") == "1" else "",
            "comment": h.get("Comment", ""), "lines": lines}
    return base


def build_sale_xml(a):
    if a.get("copy_from_document_id"):
        base = _lines_from_doc(a["copy_from_document_id"])
        base.update({k: v for k, v in a.items() if v not in (None, "", [])})
        a = base
    sale_type = a.get("sale_type") or "sales_invoice"
    if sale_type not in DRAFT_TYPES:
        raise RuntimeError(f"sale_type must be one of {sorted(DRAFT_TYPES)}")
    if not (a.get("client_id") or a.get("client_name")):
        raise RuntimeError("client_id or client_name is required")
    lines = a.get("lines") or []
    if not lines:
        raise RuntimeError("at least one line is required")
    client = _x("ClientID", a.get("client_id")) or _x("ClientName", a.get("client_name"))
    pay = ""
    if a.get("pay_term_days") not in (None, ""):
        pay = f"<PayTerm><PayTermType>1</PayTermType>{_x('PayTermDays', a['pay_term_days'])}</PayTerm>"
    period = ""
    if a.get("period_start") or a.get("period_end"):
        period = ("<InvoicePeriod><PeriodType>9</PeriodType>" + _x("PeriodStart", a.get("period_start"))
                  + _x("PeriodEnd", a.get("period_end")) + "</InvoicePeriod>")
    li_xml = ""
    for l in lines:
        li_xml += ("<LineItem>" + _ref("Account", "AccountID", l.get("account_id"))
                   + _ref("Item", "ItemID", l.get("item_id")) + _x("Description", l.get("description"))
                   + _x("Qty", l.get("qty", 1)) + _x("Price", l.get("price"))
                   + _ref("Unit", "UnitID", l.get("unit_id"))
                   + _ref("TaxKey", "TaxKeyID", l.get("tax_key_id")) + "</LineItem>")
    inc = a.get("include_tax")
    inc = ("true" if inc in (True, "true") else "false") if inc not in (None, "") else ""
    return ("<Sale><Header><Document>" + _x("DocumentDate", a.get("document_date"))
            + _x("DocumentRef", a.get("document_ref")) + f"<Client>{client}</Client></Document>"
            + _x("SaleType", sale_type) + _x("Operation", a.get("operation") or "sell_services")
            + _x("Currency", a.get("currency")) + _x("IncludeTax", inc) + _x("DateDue", a.get("due_date"))
            + _x("Comment", a.get("comment")) + period + pay
            + "</Header><LineItems>" + li_xml + "</LineItems></Sale>")


def create_draft(a):
    xml_body = build_sale_xml(a)
    if a.get("confirm") is not True:
        return ("PREVIEW ONLY, nothing created. Show this to the user and get an explicit yes, "
                "then call again with the same arguments and confirm=true.\n\n" + xml_body)
    resp = raw_post("/api/sale", xml_body)
    doc_id = ET.fromstring(resp).findtext(".//DocumentID")
    if not doc_id:
        return "Unexpected response: " + resp.decode("utf-8", "replace")[:1000]
    check = fetch(f"/api/sale/{doc_id}")
    return f"Draft created: DocumentID {doc_id}. It stays a draft; approve/send it in PayTraq yourself.\n\n{check}"


LINE_SCHEMA = {"type": "object", "properties": {
    "description": {"type": "string"}, "qty": {"type": "number"}, "price": {"type": "number"},
    "item_id": {"type": "string", "description": "From /api/services or /api/products"},
    "tax_key_id": {"type": "string", "description": "From /api/taxKeys"},
    "account_id": {"type": "string"}, "unit_id": {"type": "string"}}}

TOOLS["paytraq_create_draft_invoice"] = {
    "description": (
        "Create a DRAFT sales invoice (or proforma/estimate) in PayTraq. Never approves, posts or sends. "
        "Two steps: call without confirm to get a preview, show it to the user, and only after the user "
        "says yes call again with confirm=true. Use copy_from_document_id to reuse client, currency, terms "
        "and lines of an earlier invoice; any argument given overrides the copied value."),
    "inputSchema": {"type": "object", "properties": {
        "copy_from_document_id": {"type": "string", "description": "Earlier sale DocumentID to copy"},
        "client_id": {"type": "string"}, "client_name": {"type": "string"},
        "sale_type": {"type": "string", "enum": sorted(DRAFT_TYPES)},
        "operation": {"type": "string", "enum": ["sell_services", "sell_goods", "other_income"]},
        "document_date": {"type": "string", "description": "YYYY-MM-DD"},
        "document_ref": {"type": "string", "description": "Leave empty for PayTraq numbering"},
        "due_date": {"type": "string", "description": "YYYY-MM-DD"},
        "pay_term_days": {"type": "integer"},
        "currency": {"type": "string", "description": "e.g. EUR, USD"},
        "include_tax": {"type": "boolean"},
        "period_start": {"type": "string"}, "period_end": {"type": "string"},
        "comment": {"type": "string"},
        "lines": {"type": "array", "items": LINE_SCHEMA},
        "confirm": {"type": "boolean", "description": "true only after the user approved the preview"}}},
    "run": create_draft,
    "write": True,
}


def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(req):
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        return {"protocolVersion": req.get("params", {}).get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "paytraq", "version": __version__}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": t["description"], "inputSchema": t["inputSchema"],
                           "annotations": ({"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False}
                                           if t.get("write") else {"readOnlyHint": True})}
                          for n, t in TOOLS.items()]}
    if method == "tools/call":
        p = req.get("params", {})
        tool = TOOLS.get(p.get("name"))
        if not tool:
            raise KeyError(f"Unknown tool {p.get('name')}")
        try:
            text = tool["run"](p.get("arguments") or {})
            return {"content": [{"type": "text", "text": text}]}
        except Exception as e:  # report as tool error, not protocol error
            return {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}
    if rid is None:
        return None  # notification
    raise KeyError(f"Method not found: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        rid = req.get("id")
        try:
            result = handle(req)
            if rid is not None:
                send({"jsonrpc": "2.0", "id": rid, "result": result})
        except KeyError as e:
            if rid is not None:
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": str(e)}})
        except Exception as e:
            log(f"error: {e}")
            if rid is not None:
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()
