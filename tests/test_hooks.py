"""The hook that asks before a change through the MCP server, which has no --yes guard."""
import json, os, re, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as fh:
        return json.load(fh)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.entry = read("hooks", "hooks.json")["hooks"]["PreToolUse"][0]
        server = next(iter(read(".mcp.json")["mcpServers"]))
        self.prefix = "mcp__plugin_%s_%s__" % (read(".claude-plugin", "plugin.json")["name"], server)

    def asks(self, tool):
        return bool(re.search(self.entry["matcher"], self.prefix + tool))

    def test_every_change_in_the_api_map_asks_and_no_read_does(self):
        quiet = set()
        for op in read("bin", "rocket_endpoints.json")["operations"].values():
            tool = op["method"].lower() + re.sub(r"[{}]", "", op["path"]).replace("/", "_")
            if op["method"] == "GET":
                self.assertFalse(self.asks(tool), tool)
            elif not self.asks(tool):
                self.assertFalse(op["destructive"], tool)
                quiet.add(tool)
        self.assertEqual(quiet, {"post_v1_sites_id_cache_purge", "post_v1_sites_id_cache_purge_everything",
                                 "post_v1_password_strength", "post_v1_users_password_strength",
                                 "post_v1_users_generate_password"})

    def test_tools_that_only_the_server_has_ask_too(self):
        # Names as the server gives them: some are shortened, and some are not in the public API map.
        for tool in ("post_v1_billing_invoices_invoice_id_74851e71", "delete_v1_billing_pay_meths_pay_meth_id",
                     "post_v1_domains_register", "post_v1_domains_domain_id_renew", "post_v1_domains_transfer",
                     "delete_v1_domains_domain_id_dns_reco_5d560345", "post_v1_users_password_strength_reset", "post_v1_sites_id_cache_purge_rules", "future_v1_tool"):
            self.assertTrue(self.asks(tool), tool)

    def test_the_answer_is_a_question(self):
        # Single quotes hold it in sh, Git Bash and PowerShell alike, so it may hold none itself.
        text = re.fullmatch(r"echo '([^'\\]+)'", self.entry["hooks"][0]["command"]).group(1)
        answer = json.loads(text)["hookSpecificOutput"]
        self.assertEqual((answer["hookEventName"], answer["permissionDecision"]), ("PreToolUse", "ask"))


if __name__ == "__main__":
    unittest.main()
