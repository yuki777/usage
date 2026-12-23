"""usage のキャッシュとおすすめ判定のテスト。

通信も認証情報の読み取りもしない。キャッシュは一時ディレクトリに置く。
実行: python3 tests/test_usage.py
"""

import importlib.machinery
import importlib.util
import io
import json
import os
import ssl
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
sys.dont_write_bytecode = True

SCRIPT = str(Path(__file__).resolve().parent.parent / "usage")
loader = importlib.machinery.SourceFileLoader("usage_cli", SCRIPT)
usage = importlib.util.module_from_spec(importlib.util.spec_from_loader("usage_cli", loader))
loader.exec_module(usage)

WEEK = 10080


class AgentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, XDG_CONFIG_HOME=tmp.name, XDG_CACHE_HOME=tmp.name, HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(tmp.name) / "usage/config.json"
        self.path.parent.mkdir()
        self.team = str(Path(tmp.name) / ".claude-team")
        self.cli = [
            "--provider", "claude", "--name", "Claude Personal",
            "--provider", "claude", "--id", "claude-team", "--name", "Claude Team",
            "--config-dir", "~/.claude-team",
        ]

    def test_no_targets_shows_help_without_fetching(self):
        help_text = io.StringIO()
        with redirect_stdout(help_text), self.assertRaises(SystemExit):
            usage.parse_args(["--help"])
        for argv in ([], ["--no-cache"], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(argv=argv), patch.object(sys, "argv", ["usage", *argv]), \
                    patch.object(usage, "gather") as gather, redirect_stdout(out), redirect_stderr(err):
                with self.assertRaises(SystemExit) as exit_info:
                    usage.main()
                gather.assert_not_called()
                json_mode = "--json" in argv
                self.assertEqual(exit_info.exception.code, 2 if json_mode else 0)
                self.assertEqual(out.getvalue(), "" if json_mode else help_text.getvalue())
                self.assertEqual(err.getvalue(), help_text.getvalue() if json_mode else "")

    def test_explicit_ids_without_config(self):
        agents = usage.parse_args(["grok", "claude", "--json"])[1]
        self.assertEqual([a.id for a in agents], ["claude", "grok"])

    def test_xdg_fallback(self):
        for value in ("", "relative"):
            with patch.dict(os.environ, XDG_CONFIG_HOME=value):
                self.assertEqual(usage.config_path(), Path.home() / ".config/usage/config.json")

    def test_config_matches_cli_and_filters_in_config_order(self):
        self.path.write_text(json.dumps({"agents": [
            {"provider": "claude", "name": "Claude Personal"},
            {"provider": "claude", "id": "claude-team", "name": "Claude Team", "config-dir": "~/.claude-team"},
            {"provider": "grok"},
        ]}))
        self.assertEqual([a.id for a in usage.parse_args([])[1]], ["claude", "claude-team", "grok"])
        agents = usage.parse_args(["claude-team", "claude"])[1]
        self.assertEqual(agents, usage.parse_args(self.cli)[1])
        self.assertEqual(agents[0].config_dir, "")
        self.assertEqual(agents[1].config_dir, self.team)
        self.assertEqual(usage.parse_args(["claude-team"])[1], agents[1:])

    def test_direct_mode_ignores_bad_config(self):
        self.path.write_text("{")
        self.assertEqual(usage.parse_args(["--provider=codex"])[1], [usage.Agent("codex", "codex", "Codex")])

    def test_bad_inputs(self):
        with redirect_stderr(io.StringIO()):
            for argv in (["--name", "Team"], ["--provider", "claude", "codex"],
                         ["--provider", "claude", "--provider", "claude"],
                         ["--provider", "codex", "--config-dir", "/tmp"],
                         ["--provider", "claude", "--id", "a", "--id", "b"], ["unknown"]):
                with self.subTest(argv=argv), self.assertRaises(SystemExit) as error:
                    usage.parse_args(argv)
                self.assertEqual(error.exception.code, 2)
            for data in ("{", "{}", '{"agents":[]}', '{"agents":[{"provider":"claude","config_dir":"/tmp"}]}'):
                self.path.write_text(data)
                with self.subTest(data=data), self.assertRaises(SystemExit):
                    usage.parse_args([])

    def test_priority_is_read_from_config_only(self):
        priority = {"grok": -1, "claude:fable": 2}
        self.path.write_text(json.dumps({"agents": [{"provider": "claude"}, {"provider": "grok"}], "priority": priority}))
        self.assertEqual(usage.parse_args([])[2], priority)
        # 表示対象を絞っても、対象外の ID への指定はエラーにしない
        self.assertEqual(usage.parse_args(["claude"])[2], priority)
        self.assertEqual(usage.parse_args(["--provider", "grok"])[2], {})

    def test_bad_priority_is_rejected(self):
        for priority in (None, [], {"grok": "1"}, {"grok": 1.5}, {"grok": True},
                         {"codex": 1}, {"grok:": 1}, {"grok:Fable": 1}):
            self.path.write_text(json.dumps({"agents": [{"provider": "grok"}], "priority": priority}))
            with self.subTest(priority=priority), redirect_stderr(io.StringIO()) as errors, \
                    self.assertRaises(SystemExit) as error:
                usage.parse_args([])
            self.assertEqual(error.exception.code, 2)
            self.assertIn("priority", errors.getvalue())

    def test_priority_reaches_json_and_text(self):
        self.path.write_text(json.dumps(
            {"agents": [{"provider": "codex"}, {"provider": "grok"}], "priority": {"grok": -1}}))
        fetchers = {
            "codex": ("Codex", lambda timeout: {"rows": [usage.row("週間", 60)]}),
            "grok": ("Grok", lambda timeout: {"rows": [usage.row("週間", 0)]}),
        }
        outputs = []
        for argv in (["usage", "--json"], ["usage"]):
            output = io.StringIO()
            with patch.dict(usage.SERVICES, fetchers), patch.object(sys, "argv", argv), redirect_stdout(output):
                self.assertEqual(usage.main(), 0)
            outputs.append(output.getvalue())
        data = json.loads(outputs[0])
        self.assertEqual((data["schema"], data["recommended"]), (1, ["codex", "grok"]))
        self.assertEqual([m["priority"] for m in data["models"]], [0, -1])
        self.assertEqual(outputs[1].count("（優先度"), 1)
        self.assertIn("0% 使用で余裕あり（優先度 -1）", outputs[1])

    def test_same_source_with_different_ids_is_rejected(self):
        for directory in ([], ["--config-dir", "~/.claude-team"]):
            argv = ["--provider", "claude", *directory, "--provider", "claude", "--id", "team", *directory]
            with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
                usage.parse_args(argv)
            self.assertIn("取得先が同じ", errors.getvalue())

    def test_cache_separates_directories_even_with_default_id(self):
        def fetch(timeout, directory=None):
            return {"rows": [usage.row("週間", 80 if directory else 10)]}

        with patch.dict(usage.SERVICES, claude=("Claude", fetch)):
            def read(*options):
                agents = usage.parse_args(["--provider", "claude", *options])[1]
                return usage.gather(agents, 5, 300, time.time())[0]

            self.assertEqual(read()["rows"][0]["used"], 10)
            self.assertEqual(read("--config-dir", self.team)["rows"][0]["used"], 80)
            cached = read("--config-dir", "~/.claude-team/", "--name", "Team")
            self.assertEqual((cached["cached"], cached["name"]), (True, "Team"))
            self.assertEqual(read()["rows"][0]["used"], 10)

    def test_json_and_partial_failure(self):
        def fetch(timeout, directory=None):
            if directory:
                raise usage.Unavailable("未ログイン")
            rows = [usage.row("週間", 10), usage.row("週間", 95, scope="Fable")]
            return {"base_limits_all": True, "rows": rows}

        output = io.StringIO()
        with patch.dict(usage.SERVICES, claude=("Claude", fetch)), redirect_stdout(output), \
                patch.object(sys, "argv", ["usage", "--json", *self.cli]):
            self.assertEqual(usage.main(), 0)
        data = json.loads(output.getvalue())
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["recommended"], ["claude"])
        self.assertCountEqual(data["avoid"], ["claude:fable", "claude-team"])
        self.assertEqual([s["name"] for s in data["services"]], ["Claude Personal", "Claude Team"])
        models = {m["id"]: m for m in data["models"]}
        self.assertEqual(models["claude"]["name"], "Claude Personal（Opus他）")
        self.assertEqual(models["claude"]["excludes"], ["Fable"])
        self.assertEqual(models["claude:fable"]["name"], "Claude Personal（Fable）")
        self.assertNotIn(self.team, output.getvalue())

    def test_help_example_routes_two_accounts_and_keeps_limits_separate(self):
        import shlex

        help_text = io.StringIO()
        with redirect_stdout(help_text), self.assertRaises(SystemExit):
            usage.parse_args(["--help"])
        example = help_text.getvalue().split("まとめて確認\n", 1)[1].split("\n\n")[0]
        argv = shlex.split(example.replace(chr(92) + "\n", ""))

        def lookup(command, timeout):
            service = command[command.index("-s") + 1]
            account = "personal" if service == "Claude Code-credentials" else "team"
            return {"claudeAiOauth": {"accessToken": account}}

        def response(url, account, *args):
            return {"seven_day": {"utilization": {"personal": 95, "team": 10}[account]}}

        output = io.StringIO()
        with patch.object(usage, "run_json", lookup), patch.object(usage, "http_json", response), \
                patch.object(sys, "argv", argv + ["--json"]), redirect_stdout(output):
            self.assertEqual(usage.main(), 0)
        data = json.loads(output.getvalue())
        self.assertEqual(data["recommended"], ["claude-team"])
        self.assertEqual(data["avoid"], ["claude"])

    def test_missing_team_does_not_try_default(self):
        with patch.object(usage, "run_json", side_effect=usage.Unavailable("未登録")) as lookup:
            result = usage.collect(usage.parse_args(self.cli)[1][1], 5)
        self.assertIn("error", result)
        lookup.assert_called_once()
        self.assertNotIn("Claude Code-credentials", lookup.call_args[0][0])


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.calls = 0
        self.fail = False
        self.reset = int(self.now) + 3600
        self.services = usage.SERVICES
        usage.SERVICES = {"a": ("A", self.fetch)}
        usage.cache_path().unlink(missing_ok=True)

    def tearDown(self):
        usage.SERVICES = self.services

    def fetch(self, timeout):
        self.calls += 1
        if self.fail:
            raise usage.Unavailable("だめ")
        return {"rows": [usage.row("週間", 10, self.reset, WEEK)], "notes": []}

    def run_at(self, ttl, offset):
        """(今回取得した回数, キャッシュを使ったか) を返す。"""
        before = self.calls
        result = usage.gather([usage.Agent("a", "a", "A")], 5, ttl, self.now + offset)[0]
        return self.calls - before, result["cached"]

    def test_reuses_within_ttl_and_refetches_after(self):
        self.assertEqual(self.run_at(300, 0), (1, False))
        self.assertEqual(self.run_at(300, 10), (0, True))
        self.assertEqual(self.run_at(300, 400), (1, False))

    def test_no_cache_refetches_and_still_saves(self):
        self.run_at(300, 0)
        self.assertEqual(self.run_at(0, 10), (1, False))
        self.assertEqual(self.run_at(300, 20), (0, True))

    def test_refetches_once_a_window_has_reset(self):
        self.reset = int(self.now) + 100
        self.run_at(0, 0)
        self.assertEqual(self.run_at(300, 50), (0, True))
        self.assertEqual(self.run_at(300, 101), (1, False))

    def test_failures_are_cached_only_briefly(self):
        self.fail = True
        self.run_at(0, 0)
        self.assertEqual(self.run_at(300, 30), (0, True))
        self.assertEqual(self.run_at(300, 70), (1, False))

    def test_expired_preview_is_never_a_result(self):
        self.run_at(300, 0)
        self.fail = True
        agent = usage.Agent("a", "a", "A")
        frames = []
        result = usage.gather([agent], 5, 600, self.now + 700,
                              lambda _, ready, old: frames.append((list(ready), list(old))))
        self.assertEqual(frames, [([], ["a"])])
        self.assertIn("error", result[0])
        self.assertNotIn("rows", result[0])

    def test_invalid_reset_or_bypassed_previous_value_is_hidden(self):
        agent = usage.Agent("a", "a", "A")
        for ttl, used, reset in [(600, None, self.reset), (600, 5, self.now), (0, 5, self.reset)]:
            entry = {"rows": [{"label": "週間", "used": used, "reset": reset}], "fetched_at": self.now - 7200}
            usage.save_cache({agent.cache_key: entry})
            frames = []
            result = usage.gather([agent], 5, ttl, self.now, lambda _, ready, old: frames.append(list(old)))
            self.assertEqual(frames, [[]])
            self.assertFalse(result[0]["cached"])

    def test_progress_follows_completion_but_output_follows_config(self):
        agents = [usage.Agent("a", key, key) for key in ("slow", "fast", "cached")]
        usage.gather(agents[-1:], 5, 0, self.now)
        release = threading.Event()
        frames = []
        collect = usage.collect

        def fetch(agent, timeout):
            if agent.id == "slow":
                self.assertTrue(release.wait(3))
            return collect(agent, timeout)

        def progress(_, ready, previous):
            frames.append(list(ready))
            if "fast" in ready:
                release.set()

        with patch.object(usage, "collect", fetch):
            result = usage.gather(agents, 5, 600, time.time(), progress)
        self.assertEqual(frames, [["cached"], ["cached", "fast"]])
        self.assertEqual([r["key"] for r in result], ["slow", "fast", "cached"])

    def test_grok_starts_in_first_batch_with_many_claude_profiles(self):
        agents = [usage.Agent("claude", f"c{i}", "Claude") for i in range(8)]
        agents.append(usage.Agent("grok", "grok", "Grok"))
        started = threading.Event()

        def fetch(agent, timeout):
            if agent.provider == "grok":
                started.set()
            self.assertTrue(started.wait(3))
            return {"key": agent.id}

        with patch.object(usage, "collect", fetch):
            results = usage.gather(agents, 5, 0, self.now)
        self.assertEqual([r["key"] for r in results], [a.id for a in agents])

    def test_progress_is_terminal_only(self):
        for tty, args, term, live in [(True, [], "xterm", True), (False, [], "xterm", False),
                                      (True, ["--json"], "xterm", False), (True, [], "dumb", False)]:
            out = io.StringIO()
            out.isatty = lambda: tty
            with patch.dict(os.environ, TERM=term), redirect_stdout(out), \
                    patch.object(sys, "argv", ["usage", "--provider", "a", "--no-cache", "--no-color", *args]):
                self.assertEqual(usage.main(), 0)
            text = out.getvalue()
            self.assertEqual("取得中" in text, live)
            self.assertEqual("\033[" in text, live)
            if args:
                self.assertEqual(json.loads(text)["schema"], 1)
            else:
                self.assertEqual(text.count("おすすめ判定"), 1)

    def test_preview_shows_age_and_clips_to_terminal_width(self):
        agent = usage.Agent("a", "a", "A")
        old = {"fetched_at": time.time() - 900, "rows": [usage.row("週間", 20)]}
        out = io.StringIO()
        with redirect_stdout(out), patch.object(usage.shutil, "get_terminal_size", return_value=(80, 24)):
            usage.Progress()([agent], {}, {"a": old})
        self.assertIn("更新中（前回", out.getvalue())
        self.assertIn("20.0% 使用", out.getvalue())
        self.assertLessEqual(usage.width(usage.clip("文字列の長い名前", 9)), 9)

    def test_cache_file_is_private(self):
        self.run_at(300, 0)
        self.assertEqual(os.stat(usage.cache_path()).st_mode & 0o777, 0o600)

    def test_malformed_entries_are_not_used(self):
        now = self.now
        for bad in ({"fetched_at": now}, {"fetched_at": now, "rows": []}, {"fetched_at": now, "rows": [{"x": 1}]}, "x", None):
            self.assertFalse(usage.fresh(bad, 300, now), bad)
        self.assertTrue(usage.fresh({"fetched_at": now, "error": "e"}, 300, now))


class JudgeTest(unittest.TestCase):
    def setUp(self):
        self.now = time.time()

    def models(self, services):
        return {m["id"]: m for m in usage.judge_models(services, self.now)}

    def day(self, days=1):
        return int(self.now) + days * 86400

    def test_thresholds(self):
        rows = {"ok": 10, "warn": 75, "crit": 90, "full": 100}
        services = [{"key": k, "name": k, "rows": [usage.row("週間", used, None, WEEK)]} for k, used in rows.items()]
        status = {k: m["status"] for k, m in self.models(services).items()}
        self.assertEqual(status, {"ok": "recommended", "warn": "caution", "crit": "avoid", "full": "avoid"})

    def test_fast_pace_is_caution(self):
        # 週の 1/7 しか経っていないのに 60% 使っている
        services = [{"key": "p", "name": "P", "rows": [usage.row("週間", 60, self.day(6), WEEK)]}]
        self.assertEqual(self.models(services)["p"]["status"], "caution")

    def test_fetch_failure_and_block_are_avoid(self):
        services = [
            {"key": "e", "name": "E", "error": "取れない"},
            {"key": "b", "name": "B", "blocked": "制限中", "rows": [usage.row("週間", 5, self.day(), WEEK)]},
        ]
        models = self.models(services)
        self.assertEqual(models["e"]["status"], "avoid")
        self.assertIn("取れない", models["e"]["reason"])
        self.assertEqual((models["b"]["status"], models["b"]["reason"]), ("avoid", "制限中"))

    def test_base_limit_also_binds_scoped_models(self):
        # 全モデル枠が上限なら、別枠に余裕があるモデルも使えない
        services = [{"key": "c", "name": "C", "base_limits_all": True, "rows": [
            usage.row("5時間（全モデル）", 100, int(self.now) + 600, 300),
            usage.row("週間（X）", 20, self.day(), WEEK, scope="X"),
        ]}]  # fmt: skip
        models = self.models(services)
        self.assertEqual(models["c:x"]["status"], "avoid")
        self.assertEqual(models["c"]["excludes"], ["X"])
        self.assertEqual(models["c"]["name"], "C（X 以外）")

    def test_independent_scopes_do_not_share_limits(self):
        services = [{"key": "g", "name": "G", "rows": [
            usage.row("週間", 95, None, WEEK),
            usage.row("週間（T）", 10, None, WEEK, scope="T"),
        ]}]  # fmt: skip
        models = self.models(services)
        self.assertEqual((models["g"]["status"], models["g:t"]["status"]), ("avoid", "recommended"))

    def test_order_is_status_then_remaining(self):
        services = [
            {"key": "a", "name": "A", "rows": [usage.row("週間", 95, None, WEEK)]},
            {"key": "b", "name": "B", "rows": [usage.row("週間", 40, None, WEEK)]},
            {"key": "c", "name": "C", "rows": [usage.row("週間", 5, None, WEEK)]},
        ]
        self.assertEqual([m["id"] for m in usage.judge_models(services, self.now)], ["c", "b", "a"])

    def test_priority_orders_within_same_status(self):
        services = [
            {"key": "low", "name": "L", "rows": [usage.row("週間", 0, None, WEEK)]},
            {"key": "x", "name": "X", "rows": [usage.row("週間", 10, None, WEEK)]},
            {"key": "y", "name": "Y", "rows": [usage.row("週間", 40, None, WEEK)]},
            {"key": "warn", "name": "W", "rows": [usage.row("週間", 80, None, WEEK)]},
        ]
        models = usage.judge_models(services, self.now, {"low": -1, "warn": 5})
        self.assertEqual([m["id"] for m in models], ["x", "y", "low", "warn"])

    def test_priority_of_agent_covers_scopes_unless_overridden(self):
        services = [{"key": "c", "name": "C", "rows": [
            usage.row("週間", 10, None, WEEK),
            usage.row("週間（X）", 10, None, WEEK, scope="X"),
        ]}]  # fmt: skip

        def priorities(priority):
            return {m["id"]: m["priority"] for m in usage.judge_models(services, self.now, priority)}

        self.assertEqual(priorities({"c": -1}), {"c": -1, "c:x": -1})
        self.assertEqual(priorities({"c": -1, "c:x": 0}), {"c": -1, "c:x": 0})
        self.assertEqual(priorities({"c:x": 1, "c:gone": 3}), {"c": 0, "c:x": 1})


class GeminiTest(unittest.TestCase):
    def test_five_hour_row_comes_before_weekly(self):
        # agy が返す順（週間が先）のまま渡す
        groups = {"groups": [
            {"name": "Gemini Models", "buckets": [
                {"window": "monthly", "remaining_fraction": 0.5},
                {"window": "weekly", "remaining_fraction": 0.75},
                {"window": "5h", "remaining_fraction": 0.25},
            ]},
            {"name": "Claude and GPT models", "buckets": [{"window": "5h", "remaining_fraction": 1}]},
        ]}  # fmt: skip
        for data in (groups, {"status": "SUCCESS", "command": {"data": groups}}):
            with self.subTest(keys=list(data)), patch.object(usage, "run_json", return_value=data):
                rows = usage.fetch_gemini(5)["rows"]
                self.assertEqual(
                    [(r["label"], r["used"]) for r in rows],
                    [("5時間（Gemini）", 75), ("週間（Gemini）", 25), ("monthly（Gemini）", 50)],
                )


class GrokTest(unittest.TestCase):
    def test_official_timeout_skips_fallback(self):
        with patch.object(usage, "grok_official", return_value=None), \
                patch.object(usage.time, "monotonic", side_effect=[10, 15]), patch.object(Path, "read_text") as read:
            with self.assertRaises(usage.Unavailable):
                usage.fetch_grok(5)
            read.assert_not_called()

    def test_fallback_uses_remaining_budget(self):
        with patch.object(usage, "grok_official", return_value=None), \
                patch.object(usage.time, "monotonic", side_effect=[10, 12, 13]), \
                patch.object(Path, "read_text", return_value='[{"key":"test"}]'), \
                patch.object(usage, "http_json", return_value={"config": {"creditUsagePercent": 5}}) as http:
            usage.fetch_grok(5)
            self.assertEqual(http.call_args.args[3], 2)


class HttpJsonTest(unittest.TestCase):
    def fail_with(self, reason):
        error = urllib.error.URLError(reason)
        with patch.object(usage.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(usage.Unavailable) as caught:
                usage.http_json("https://example.invalid", "token", {}, 5, "")
        return str(caught.exception)

    def test_certificate_error_is_not_reported_as_network(self):
        message = self.fail_with(ssl.SSLCertVerificationError("certificate verify failed"))
        self.assertIn("証明書", message)
        self.assertNotIn("ネットワーク", message)

    def test_other_connection_errors_point_to_network(self):
        self.assertIn("ネットワーク", self.fail_with(OSError("unreachable")))


if __name__ == "__main__":
    unittest.main()
