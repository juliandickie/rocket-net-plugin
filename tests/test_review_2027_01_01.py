"""Faults found in the 1 January 2027 review. Each test failed before its fix."""
import io, json, os, stat, sys, tempfile, time, unittest, urllib.error
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from test_rocket import load_module


class Base(unittest.TestCase):
    def setUp(self):
        self.rocket = load_module()
        self.dir = tempfile.mkdtemp()
        self.rocket.TOKEN_CACHE = os.path.join(self.dir, ".token")
        self.config = os.path.join(self.dir, "config.json")
        with open(self.config, "w") as fh:
            json.dump({"username": "a@x.com", "password": "p"}, fh)
        for name in ("ROCKET_API_TOKEN", "ROCKET_BASE_URL", "ROCKETNET_USERNAME", "ROCKETNET_PASSWORD"):
            os.environ.pop(name, None)

    def run_cli(self, *argv, answer=None):
        """(exit code or message, stdout, stderr, the requests that would have been sent)"""
        sent = []

        def fake(method, url, token=None, body=None, timeout=30):
            sent.append((method, url, body))
            return {"token": "t"} if url.endswith("/v1/login") else ({} if answer is None else answer)
        out, err, code = io.StringIO(), io.StringIO(), 0
        with mock.patch.object(self.rocket, "http_request", fake), redirect_stdout(out), redirect_stderr(err), \
             mock.patch("sys.stdin", io.StringIO()):
            try:
                self.rocket.main([*argv, "--config", self.config] if "--" not in argv else list(argv))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue(), [s for s in sent if not s[1].endswith("/v1/login")]

    def wp(self, *argv, answer=None):
        i = argv.index("--") if "--" in argv else len(argv)
        return self.run_cli("wpcli", "--config", self.config, *argv[:i], *(argv[i:] or ("--",)), answer=answer)


class WpCli(Base):
    def test_dry_run_before_the_dashes_sends_nothing(self):
        for argv in (("42", "--dry-run", "--", "post", "delete", "5"), ("--dry-run", "42", "--", "post", "delete", "5")):
            code, out, _, sent = self.wp(*argv)
            self.assertEqual((code, sent), (0, []))
            self.assertEqual(json.loads(out)["body"], {"command": "post delete 5"})

    def test_a_rocket_flag_without_the_dashes_is_refused(self):
        with mock.patch.object(self.rocket, "call_api") as api, self.assertRaises(SystemExit) as stop:
            self.rocket.main(["wpcli", "--config", self.config, "42", "--dry-run", "option", "get", "x"])
        self.assertIn("before the --", str(stop.exception.code))
        api.assert_not_called()

    def test_an_argument_with_spaces_stays_one_argument(self):
        def command(*args):
            return self.wp("42", "--", *args)[3][0][2]["command"]
        self.assertEqual(command("post", "update", "12", "--post_title=My new title"),
                         'post update 12 "--post_title=My new title"')
        self.assertEqual(command("option", "get", "blogname"), "option get blogname")
        # a whole command as one string, and an argument quoted by hand, go as they are
        self.assertEqual(command("plugin get x --field=version"), "plugin get x --field=version")
        self.assertEqual(command("db", "query", '"SELECT 1 FROM x"'), 'db query "SELECT 1 FROM x"')
        self.assertEqual(command("post", "update", "1", '--post_title="A b"'), 'post update 1 --post_title="A b"')
        # a stray double quote would let the server split the value into new arguments
        for bad in ('--post_title=He said "hi" --post_status=draft', '"a" b "c"', '5" pipe', '5"'):
            code, _, _, sent = self.wp("42", "--", "post", "update", "1", bad)
            self.assertIn("would split it", str(code))
            self.assertEqual(sent, [])

    def test_commands_that_destroy_data_need_yes(self):
        for command in (["db", "reset"], ["db", "drop", "--yes"], ["site", "empty"], ["user", "delete", "3"],
                        ["search-replace", "a", "b"], ["--skip-plugins", "db", "clean"], ["db reset --yes"],
                        ["plugin", "uninstall", "x"], ["db", "import", "x.sql"],
                        ['db "reset"'], ["--skip-plugins", "--user=Jane Doe", "db", "reset"], ["wp db reset"], ["wp", "db", "query", "DROP TABLE x"],
                        ["db", "query", "select 1 \\G drop table x"], ["db", "query", "select 1 \\d | drop table x"],
                        ["db", "query", "select 1\n delimiter |\n drop table x|"],
                        ["db", "query", "select 1 delimiter |\n drop table x|"], ["db", "query", "select 1 as xdelimiter |\n drop table x|"], ["db", "query", "select 1\nsystem rm x"], ["db", "query", "SELECT 1", "--init-command=DROP TABLE x"],
                        ["db", "query", '"DROP TABLE x"'], ["db", "query", "delete from x"],
                        ["db", "query", "SELECT 1; DROP TABLE x"], ['db query "SELECT 1; DROP TABLE x"'],
                        ["db", "query", "SELECT 1", "--execute=DROP TABLE x"],
                        # a quoted flag value must not pass for the command, a SELECT or a dry run
                        ["--user=a cache", "db", "reset"], ["db", "--x=a query select", "reset"],
                        ["db", "query", "--x=a select", "DROP TABLE x"], ["search-replace", "a", "b --dry-run c"],
                        ["db 'reset'"], ["post", "meta", "delete", "5", "k"]):
            code, _, _, sent = self.wp("42", "--", *command)
            self.assertIn("--yes", str(code), command)
            self.assertEqual(sent, [], command)
            self.assertEqual(len(self.wp("42", "--yes", "--", *command)[3]), 1, command)
        cli = ("call", "app.controllers.wordpress_controller.sites_id_cli_post", "--param", "id=42", "--data", '{"command": "db", "action": "reset"}')
        self.assertIn("--yes", str(self.run_cli(*cli)[0]))
        self.assertEqual(len(self.run_cli(*cli, "--yes")[3]), 1)
        raw = ("call", self.rocket.OP_WPCLI, "--param", "id=42", "--data", '{"command": "db reset --yes"}')
        self.assertEqual(self.run_cli(*raw)[3], [])
        self.assertEqual(len(self.run_cli(*raw, "--yes")[3]), 1)
        text = ("call", self.rocket.OP_WPCLI, "--param", "id=42", "--yes", "--data", '"db reset"')
        self.assertIn("one text", str(self.run_cli(*text)[0]))
        for command in (["option", "get", "x"], ["search-replace", "a", "b", "--dry-run"], ["transient", "delete", "--all"],
                        ["cache", "flush"], ["plugin", "list"], ["db", "query", '"SELECT 1;"'], ["help", "post", "delete"],
                        ["rocket", "clean", "--confirm"], ["search-replace", "a", "b", "--export=x.sql"],
                        ["post", "update", "1", "--post_title=How to delete a db query"], ["db", "query", "show tables"],
                        ["db", "query", "SELECT * FROM x WHERE a = '' AND b = ''"], ["db query \"SELECT 1 FROM x WHERE a = '' \""],
                        ["db", "query", "DESC x"], ["db", "query", "SELECT source FROM x"], ["db", "query", "describe x"], ["db", "query", "(SELECT 1)"],
                        ["db", "query", "SELECT a FROM b WHERE c='x' AND d IN ('y', 'z')"],
                        ["db", "query", "\"SELECT a FROM b WHERE c='x' AND d='y'\""]):
            self.assertEqual(len(self.wp("42", "--", *command)[3]), 1, command)

    def test_a_wp_cli_error_is_a_failure(self):
        answer = {"success": True, "result": {"response": json.dumps({"status": 1, "data": "Notice: x\nError: The site is broken."})}}
        code, out, _, _ = self.wp("42", "--", "option", "get", "x", answer=answer)
        self.assertEqual(code, 1)
        self.assertIn("The site is broken", out)
        fine = {"success": True, "result": {"response": json.dumps({"status": 1, "data": "3.23"})}}
        self.assertEqual(self.wp("42", "--", "option", "get", "x", answer=fine)[0], 0)
        raw = ("call", self.rocket.OP_WPCLI, "--param", "id=42", "--data", '{"command": "option get x"}')
        self.assertEqual((self.run_cli(*raw, answer=answer)[0], self.run_cli(*raw, answer=fine)[0]), (1, 0))
        for data, code in (("PHP Fatal error:  Uncaught Error", 1), ("Fatal error: x", 1),
                           ("There has been a critical error on this website.", 1),
                           ("PHP Parse error: x", 1), ("ERROR 1064 (42000) at line 1: x", 1), ("My post about Error: 404", 0)):
            said = {"success": True, "result": {"response": json.dumps({"status": 1, "data": data})}}
            self.assertEqual(self.wp("42", "--", "option", "get", "x", answer=said)[0], code, data)

    def test_no_rocket_flag_reaches_wp_cli_in_front(self):
        for flag in ("--config=/tmp/x.json", "--json", "--yes", "--dry-run", "--dry", "--wait", "--timeout=60"):
            code, _, _, sent = self.wp("42", "--", flag, "option", "get", "x")
            self.assertIn("before the --", str(code), flag)
            self.assertEqual(sent, [])
        self.assertIn("no WP-CLI command", str(self.wp("42", "--")[0]))
        self.assertEqual(self.wp("42", "--", "--user=Jane Doe", "option", "get", "x")[3][0][2]["command"],
                         '"--user=Jane Doe" option get x')


class Unsure(Base):
    def test_the_tests_never_touch_the_real_token(self):
        with mock.patch.object(self.rocket, "http_request", return_value={"token": "t"}):
            self.rocket.call_api({"username": "u", "password": "p", "base_url": "https://x"}, "GET", "https://x/y")
        self.assertTrue(os.path.exists(self.rocket.TOKEN_CACHE))

    def test_an_argument_that_the_server_would_lose_is_refused(self):
        for args in (["search-replace", "foo", "", "wp_posts"], ["db", "query", "SELECT 1 WHERE a='b c'"],
                     ["search-replace", "foo", '""', "wp_posts"], ["search-replace", "foo", "''", "wp_posts"],
                     ['search-replace foo "" wp_posts'], ['search-replace foo "" "wp_posts"'], ['search-replace "a b" "" "wp_posts"'], ["post update 12 --post_title='My new title'"],
                     ["search-replace 'a' 'b --dry-run c'"], ["db query 'show tables'"]):
            code, _, _, sent = self.wp("42", "--yes", "--", *args)
            self.assertIn("over SSH", str(code), args)
            self.assertEqual(sent, [], args)
        for command, why in (("post update 12 --post_title='My new title'", "over SSH"), (["db", "reset"], "one text"), (None, "one text")):
            code, _, _, sent = self.run_cli("call", self.rocket.OP_WPCLI, "--param", "id=42", "--yes", "--data", json.dumps({"command": command}))
            self.assertIn(why, str(code))
            self.assertEqual(sent, [])

    def test_a_lost_connection_while_waiting_says_that_the_change_started(self):
        with mock.patch.object(self.rocket, "wait_for_task", side_effect=self.rocket.RocketError("network error")):
            code = self.run_cli("staging", "publish", "42", "--yes", "--wait", answer={"result": {"task_id": "7"}})[0]
            raw = ("call", self.rocket.OP_STAGING_PUBLISH, "--param", "id=42", "--yes", "--wait")
            again = self.run_cli(*raw, answer={"result": {"task_id": "7"}})[0]
        self.assertIn("has started (task 7)", str(code))
        self.assertIn("has started (task 7)", str(again))


class RightAccount(Base):
    def test_a_token_is_never_reused_for_another_account(self):
        logins = []

        def fake(method, url, token=None, body=None, timeout=30):
            logins.append(body["username"])
            return {"token": "for-" + body["username"]}
        with mock.patch.object(self.rocket, "http_request", fake), \
             mock.patch.object(self.rocket, "jwt_exp", return_value=time.time() + 9999):
            get = lambda **cfg: self.rocket.get_token({"base_url": "https://api.rocket.net", **cfg}, cache_path=self.rocket.TOKEN_CACHE)
            self.assertEqual(get(username="a@x.com", password="p"), "for-a@x.com")
            self.assertEqual(get(username="b@x.com", password="p"), "for-b@x.com")
            self.assertEqual(get(username="b@x.com", password="p"), "for-b@x.com")
            self.assertEqual(get(api_token="mine"), "mine")
            self.assertEqual(logins, ["a@x.com", "b@x.com"])
            get(username="b@x.com", password="p", base_url="https://other.test")
            self.assertEqual(len(logins), 3)
        with mock.patch.object(self.rocket, "http_request", fake), \
             mock.patch.object(self.rocket, "jwt_exp", return_value=time.time() + 30):
            get(username="c@x.com", password="p"), get(username="c@x.com", password="p")
        self.assertEqual(len(logins), 5)  # a token about to run out is not used again

    def test_a_named_config_is_not_overruled_by_the_environment(self):
        env = {"ROCKET_API_TOKEN": "other", "ROCKETNET_USERNAME": "env@x.com", "ROCKETNET_PASSWORD": "e"}
        with mock.patch.dict(os.environ, env):
            cfg = self.rocket.load_config(self.config)
            self.assertEqual((cfg["username"], cfg.get("api_token")), ("a@x.com", None))
            with mock.patch.object(self.rocket, "DEFAULT_CONFIG", self.config):
                self.assertEqual(self.rocket.load_config(self.config)["username"], "a@x.com")  # the default, named
                cfg = self.rocket.load_config()
            self.assertEqual((cfg["username"], cfg["api_token"]), ("env@x.com", "other"))
        for missing in ("/nope.json", "", self.dir):  # an unset shell variable names no account, so it must not pick the default one
            with self.assertRaises(SystemExit) as stop:
                self.rocket.load_config(missing)
            self.assertIn("no config file at " + missing, str(stop.exception))
        with open(self.config, "w") as fh:
            json.dump({"base_url": "https://api.rocket.net/"}, fh)
        self.assertEqual(self.rocket.load_config(self.config)["base_url"], "https://api.rocket.net")

    def test_a_refused_token_of_your_own_is_never_swapped_for_a_sign_in(self):
        seen = []

        def refuse(method, url, token=None, body=None, timeout=30):
            seen.append((url, token))
            raise self.rocket.AuthError("Unauthorized")
        with mock.patch.object(self.rocket, "http_request", refuse), self.assertRaises(self.rocket.AuthError):
            self.rocket.call_api({"api_token": "mine", "base_url": "https://api.rocket.net"}, "GET", "https://api.rocket.net/v1/sites")
        self.assertEqual({token for _, token in seen}, {"mine"})

    def test_the_environment_counts_only_when_no_config_is_named(self):
        for named, who in (([], "env@x.com"), (["--config", self.config], "a@x.com")):
            logins = []

            def fake(method, url, token=None, body=None, timeout=30):
                if url.endswith("/v1/login"):
                    logins.append(body["username"])
                return {"token": "t"}
            env = {"ROCKETNET_USERNAME": "env@x.com", "ROCKETNET_PASSWORD": "e"}
            with mock.patch.object(self.rocket, "DEFAULT_CONFIG", self.config), mock.patch.object(self.rocket, "http_request", fake), \
                 mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
                self.rocket.main(["sites", "list", *named])
            self.assertEqual(logins, [who])

    def test_every_call_goes_to_the_configured_address(self):
        with mock.patch.dict(os.environ, {"ROCKET_BASE_URL": "https://mock.test"}):
            sent = self.run_cli("sites", "list")[3]
        self.assertEqual(sent[0][1], "https://mock.test/v1/sites")

    @unittest.skipIf(os.name == "nt", "Windows has no Unix file modes")
    def test_the_token_file_is_private_from_the_start(self):
        seen = []
        real = os.replace
        with mock.patch("os.replace", lambda a, b: (seen.append(stat.S_IMODE(os.stat(a).st_mode)), real(a, b))), \
             mock.patch("os.chmod"):
            self.rocket._write_cache(self.rocket.TOKEN_CACHE, "t", "a@x.com")
        self.assertEqual(seen, [0o600])


class Requests(Base):
    def test_a_blank_or_odd_id_never_reaches_another_address(self):
        for bad in ("", " ", "..", ".", " 42", "42\r"):
            code, _, _, sent = self.run_cli("site", "delete", bad, "--yes")
            self.assertIn("empty or invalid", str(code))
            self.assertEqual(sent, [])
        self.assertTrue(self.run_cli("site", "delete", "9/../7", "--yes")[3][0][1].endswith("/v1/sites/9%2F..%2F7"))

    def test_a_misspelled_param_is_refused(self):
        op = self.rocket.OP_CACHE_PURGE_ALL
        code, _, _, sent = self.run_cli("call", op, "--param", "id=42", "--param", "stagng=true")
        self.assertIn("stagng", str(code))
        self.assertEqual(sent, [])
        sent = self.run_cli("call", op, "--param", "id=42", "--param", "staging=true")[3]
        self.assertTrue(sent[0][1].endswith("/sites/42/cache/purge_everything?staging=true"), sent[0][1])
        self.assertIn("name=value", str(self.run_cli("call", op, "--param", "id")[0]))

    def test_flags_are_not_dropped_when_data_is_given(self):
        code, _, _, sent = self.run_cli("settings", "update", "42", "--php-version", "8.3", "--data", "{}")
        self.assertIn("not both", str(code))
        self.assertEqual(sent, [])
        for argv in (("site", "create", "--name", "X", "--data", '{"name": "Y"}'), ("site", "clone", "42", "--label", "X", "--data", "{}"),
                     ("site", "create", "--admin-email", "a@x.com", "--data", '{"name": "Y"}'), ("site", "create", "--template-id", "7", "--data", '{"name": "Y"}')):
            code, _, _, sent = self.run_cli(*argv)
            self.assertIn("not both", str(code))
            self.assertEqual(sent, [])
        self.assertEqual(self.run_cli("site", "create", "--data", '{"name": "Y"}')[3][0][2], {"name": "Y"})

    def test_data_that_is_empty_or_broken_is_refused_in_plain_words(self):
        op = "app.controllers.wordpress_controller.sites_id_wpcli_post"
        for data, why in (("", "is empty"), ("null", "is null"), ("{bad", "not valid JSON"), ("@/nope.json", "cannot read")):
            for argv in (("call", op, "--param", "id=42", "--data", data), ("settings", "update", "42", "--data", data)):
                code, _, _, sent = self.run_cli(*argv)
                self.assertIn(why, str(code))
                self.assertEqual(sent, [])

    def test_paying_and_overwriting_need_yes(self):
        ops = self.rocket.load_endpoints()["operations"].values()
        guarded = {(o["method"], o["path"]) for o in ops if o["destructive"]}
        for op in (("POST", "/v1/billing/invoices/{invoice_id}/credit_card_payment"), ("PUT", "/v1/account/hosting_plan"),
                   ("POST", "/v1/account/hosting_plan"), ("PUT", "/v1/sites/{id}/files"), ("POST", "/v1/sites/{id}/files/extract"),
                   ("PUT", "/v1/sites/{id}/maindomain"), ("POST", "/v1/account/password"),
                   ("PATCH", "/v1/sites/users/{user_id}"), ("POST", "/v1/sites/{id}/lock")):
            self.assertIn(op, guarded)

    def test_an_answer_that_says_it_failed_is_a_failure(self):
        code, _, _, _ = self.run_cli("sites", "list", answer={"success": False, "errors": [], "messages": ["Invalid key"]})
        self.assertIn("Invalid key", str(code))

    def test_wait_says_when_there_was_nothing_to_wait_for(self):
        _, _, err, _ = self.run_cli("staging", "publish", "42", "--yes", "--wait", answer={"success": True, "result": {}})
        self.assertIn("did not wait", err)
        raw = ("call", self.rocket.OP_STAGING_PUBLISH, "--param", "id=42", "--yes", "--wait")
        self.assertIn("did not wait", self.run_cli(*raw, answer={"success": True, "result": {}})[2])


class Network(Base):
    def test_an_answer_that_cannot_be_read_leaves_a_change_uncertain_and_a_4xx_does_not(self):
        def said(method):
            with self.assertRaises(self.rocket.RocketError) as stop:
                self.rocket.http_request(method, "https://api.rocket.net/v1/sites/1", token="t")
            return str(stop.exception)
        with mock.patch.object(self.rocket, "_open", side_effect=lambda *a, **k: io.BytesIO(b"<html>")):
            self.assertIn("may or may not have happened", said("DELETE"))
            self.assertNotIn("may or may not", said("GET"))
        with mock.patch.object(self.rocket, "_open", side_effect=urllib.error.HTTPError("u", 422, "x", {}, None)):
            self.assertNotIn("may or may not", said("DELETE"))

    def test_a_lost_answer_is_an_error_and_a_change_is_uncertain(self):
        import http.client
        for error in (http.client.IncompleteRead(b""), urllib.error.HTTPError("u", 524, "x", {}, None), TimeoutError("timed out"), urllib.error.URLError("reset")):
            with mock.patch.object(self.rocket, "_open", side_effect=error):
                with self.assertRaisesRegex(self.rocket.RocketError, "may or may not have happened"):
                    self.rocket.http_request("DELETE", "https://api.rocket.net/v1/sites/1", token="t")
                with self.assertRaises(self.rocket.RocketError) as stop:
                    self.rocket.http_request("GET", "https://api.rocket.net/v1/sites", token="t")
                self.assertNotIn("may or may not", str(stop.exception))
                with self.assertRaises(self.rocket.RocketError) as stop:  # a sign-in changes nothing
                    self.rocket.http_request("POST", "https://api.rocket.net/v1/login", body={})
                self.assertNotIn("may or may not", str(stop.exception))

    def test_the_token_never_travels_over_plain_http(self):
        with mock.patch.object(self.rocket, "_open") as opened:
            with self.assertRaisesRegex(self.rocket.RocketError, "HTTPS"):
                self.rocket.http_request("GET", "http://api.rocket.net/v1/sites", token="t")
        opened.assert_not_called()

    def test_a_redirect_is_not_followed(self):
        import http.server, threading
        hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(("POST", self.headers.get("Authorization")))
                self.send_response(302); self.send_header("Location", "/other"); self.end_headers()

            def do_GET(self):
                hits.append(("GET", self.headers.get("Authorization")))
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

            def log_message(self, *a): pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaisesRegex(self.rocket.RocketError, "302"):
                self.rocket.http_request("POST", f"http://127.0.0.1:{server.server_port}/v1/x", body={})
        finally:
            server.shutdown(); server.server_close()
        self.assertEqual([h[0] for h in hits], ["POST"])


if __name__ == "__main__":
    unittest.main()
