import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from paytraq_mcp import server  # noqa: E402


def rpc(*msgs):
    data = "".join(json.dumps(m) + "\n" for m in msgs)
    out = subprocess.run([sys.executable, str(ROOT / "server.py")], input=data,
                         capture_output=True, text=True, timeout=30).stdout
    return [json.loads(line) for line in out.splitlines() if line.strip()]


class ProtocolTest(unittest.TestCase):
    def test_initialize_and_list(self):
        init, tools = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                          {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(init["result"]["serverInfo"]["version"], server.__version__)
        names = {t["name"] for t in tools["result"]["tools"]}
        self.assertIn("paytraq_create_draft_invoice", names)
        self.assertIn("paytraq_get", names)

    def test_unknown_method(self):
        (resp,) = rpc({"jsonrpc": "2.0", "id": 1, "method": "nope"})
        self.assertEqual(resp["error"]["code"], -32601)


class SafetyTest(unittest.TestCase):
    def test_refuses_state_changing_get(self):
        for path in ("/api/sale/1/approve", "/api/sale/1/void", "/api/sale/1/send"):
            with self.assertRaises(RuntimeError):
                server.fetch(path)

    def test_draft_preview_does_not_call_api(self):
        out = server.create_draft({"client_id": "1", "currency": "EUR",
                                   "lines": [{"description": "Work & more", "qty": 2, "price": 10}]})
        self.assertTrue(out.startswith("PREVIEW ONLY"))
        self.assertIn("<Description>Work &amp; more</Description>", out)
        self.assertIn("<SaleType>sales_invoice</SaleType>", out)

    def test_draft_rejects_other_sale_types(self):
        with self.assertRaises(RuntimeError):
            server.build_sale_xml({"client_id": "1", "sale_type": "credit_note", "lines": [{"price": 1}]})


if __name__ == "__main__":
    unittest.main()
