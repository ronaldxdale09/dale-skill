#!/usr/bin/env python3
"""What loop.py promises. Run: python3 test_loop.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "loop.py")


SESSIONS = ("CODEX_THREAD_ID", "GROK_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


class Loop(unittest.TestCase):
    def setUp(self):
        self.variable = "CLAUDE_CODE_SESSION_ID"
        self.temporary = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.temporary.name, "home")
        self.work = os.path.realpath(os.path.join(self.temporary.name, "work"))
        os.makedirs(self.work)

    def tearDown(self):
        self.temporary.cleanup()

    def run_it(self, *args, session="one", stdin=""):
        env = {name: value for name, value in os.environ.items() if name not in SESSIONS}
        env.update(DYNAMIC_LOOP_HOME=self.home, **{self.variable: session})
        ran = subprocess.run([sys.executable, SCRIPT] + list(args), cwd=self.work, env=env, input=stdin,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        return ran.returncode, ran.stdout

    def write(self, name, text):
        with open(os.path.join(self.work, name), "w") as file:
            file.write(text)

    def begin(self, *extra, check="cat result; grep -q good result"):
        self.write("result", "bad\n")
        code, out = self.run_it("start", "--goal", "The result is good", "--check", check, *extra)
        self.assertEqual(code, 0, out)
        return out

    def round(self, did="tried", **options):
        return self.run_it("round", "--did", did, "--why", "last result", **options)

    def stop_event(self, session="one", tasks=(), crons=()):
        event = {"session_id": session, "background_tasks": list(tasks), "session_crons": list(crons)}
        out = self.run_it("hook", stdin=json.dumps(event), session="")[1]
        return json.loads(out)["reason"] if out.strip() else None

    def test_done_is_refused_until_the_check_passes(self):
        self.begin()
        code, out = self.run_it("done", "--evidence", "it is finished, honestly")
        self.assertNotEqual(code, 0)
        self.assertIn("not done", out)
        self.write("result", "good\n")
        self.assertIn("PASS", self.round()[1])
        self.assertEqual(self.run_it("done", "--evidence", "opened result")[0], 0)
        self.assertIsNone(self.stop_event())

    def test_done_is_refused_when_the_check_itself_was_edited(self):
        self.write("rule", "good")
        self.begin("--protect", "rule", check="grep -qf rule result")
        self.write("rule", "bad")
        self.assertIn("Changed since the start", self.round()[1])
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.assertEqual(self.run_it("done", "--evidence", "x", "--check-changed", "rule was wrong")[0], 0)

    def test_a_check_that_passes_before_any_work_is_questioned(self):
        self.write("result", "good\n")
        out = self.run_it("start", "--goal", "g", "--check", "grep -q good result")[1]
        self.assertIn("passes before any work", out)

    def test_repeats_are_noticed_though_times_and_paths_differ(self):
        self.begin(check="date '+%Y-%m-%d %H:%M:%S'; echo \"1 failed in $RANDOM ms /tmp/x$RANDOM\"; exit 1")
        self.assertNotIn("Same result", self.round()[1])
        self.assertIn("Same result 2", self.round()[1])
        self.round()
        self.assertIn("Same result 4", self.round()[1])

    def test_still_running_is_not_a_repeat(self):
        self.begin(check="echo running; exit 1")
        self.round("started it")
        self.run_it("wait", "--for", "the first run")
        self.assertNotIn("Same result", self.round("started it again")[1])

    def test_a_different_failure_is_not_a_repeat(self):
        self.begin()
        self.round()
        self.write("result", "bad, 3 left\n")
        self.assertNotIn("Same result", self.round()[1])

    def test_breaking_a_passing_check_is_said(self):
        self.begin()
        self.write("result", "good\n")
        self.round()
        self.write("result", "bad\n")
        self.assertIn("broke it", self.round()[1])

    def test_rounds_end_at_the_limit_and_the_turn_may_then_end(self):
        self.begin("--rounds", "2")
        self.round()
        self.assertIn("LIMIT REACHED", self.round()[1])
        self.assertNotEqual(self.round()[0], 0)
        self.assertIsNone(self.stop_event())
        self.run_it("stop", "--reason", "limit", "--note", "still bad")
        self.assertIn("round 2 of at most 5", self.run_it("resume", "--rounds", "3")[1])

    def test_a_pass_on_the_last_round_is_not_told_to_stop(self):
        self.begin("--rounds", "1")
        self.write("result", "good\n")
        out = self.round()[1]
        self.assertNotIn("LIMIT", out)
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_an_open_loop_holds_its_own_turn_but_never_traps_it(self):
        self.begin()
        self.assertIsNone(self.stop_event(session="another"))
        for _ in range(3):
            self.assertIn("still open", self.stop_event())
        self.assertIsNone(self.stop_event())
        self.round()
        self.assertIn("still open", self.stop_event())

    def test_waiting_lets_the_turn_end_when_something_will_wake_it(self):
        self.begin()
        self.run_it("wait", "--for", "the build")
        self.assertIsNone(self.stop_event(tasks=[{"id": "a", "status": "running"}]))
        self.assertIsNone(self.stop_event(crons=[{"id": "b"}]))
        self.assertIn("nothing in this session is set to wake you", self.stop_event())
        self.assertIsNone(self.stop_event())

    def test_another_session_picks_it_up_with_its_history(self):
        self.begin()
        self.round("raised the limit")
        out = self.run_it("resume", session="two")[1]
        self.assertIn("raised the limit", out)
        self.assertIn("FAIL", out)
        self.assertNotEqual(self.round(session="one")[0], 0)
        self.assertEqual(self.round(session="two")[0], 0)

    def test_one_open_loop_for_each_session(self):
        self.begin()
        self.assertNotEqual(self.run_it("start", "--goal", "g", "--check", "true")[0], 0)
        self.assertEqual(self.run_it("start", "--goal", "g", "--check", "true", session="two")[0], 0)

    def test_a_check_that_hangs_is_cut_off(self):
        out = self.begin("--check-timeout", "1", check="echo begun; sleep 30")
        self.assertIn("timeout after 1s", out)

    def test_a_goal_no_command_can_measure_still_needs_evidence(self):
        self.assertEqual(self.run_it("start", "--goal", "Reads clearly", "--judge", "a new reader")[0], 0)
        self.assertEqual(self.round()[0], 0)
        self.assertNotEqual(self.run_it("done")[0], 0)
        self.assertEqual(self.run_it("done", "--evidence", "a fresh reader had no questions")[0], 0)

    def improve(self, *extra, start="10", better="lower"):
        self.write("size", start)
        code, out = self.run_it("start", "--goal", "Smaller", "--measure", "cat size", "--better", better, *extra)
        self.assertEqual(code, 0, out)

    def try_size(self, size):
        self.write("size", size)
        return self.round("size " + size)[1]

    def test_only_a_better_score_is_kept(self):
        self.improve()
        self.assertIn("NEW BEST", self.try_size("8"))
        self.assertIn("Undo", self.try_size("9"))
        self.assertIn("Undo", self.try_size("8"))
        self.assertIn("NEW BEST", self.try_size("7.5"))

    def test_higher_can_be_the_better_way(self):
        self.improve(better="higher")
        self.assertIn("Undo", self.try_size("8"))
        self.assertIn("NEW BEST", self.try_size("11"))

    def test_a_gain_within_the_noise_is_not_a_gain(self):
        self.improve("--min-gain", "1")
        self.assertIn("Undo", self.try_size("9.5"))
        self.assertIn("NEW BEST", self.try_size("8.5"))

    def test_a_better_score_that_breaks_the_check_does_not_count(self):
        self.write("result", "good\n")
        self.improve("--check", "grep -q good result")
        self.write("result", "bad\n")
        self.assertIn("does not count", self.try_size("1"))
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.write("result", "good\n")
        self.assertIn("NEW BEST", self.try_size("5"))

    def test_done_needs_the_target_when_there_is_one(self):
        self.improve("--target", "5")
        self.try_size("6")
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.assertIn("Target reached", self.try_size("5"))
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_done_without_a_target_needs_a_gain_that_is_still_there(self):
        self.improve()
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.try_size("6")
        self.write("size", "10")
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.write("size", "6")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_plateau_is_said(self):
        self.improve()
        self.assertNotIn("No new best", self.try_size("10") + self.try_size("10"))
        self.assertIn("No new best in 3", self.try_size("10"))

    def test_a_measure_that_prints_no_number_opens_no_loop(self):
        code, out = self.run_it("start", "--goal", "g", "--measure", "echo none", "--better", "lower")
        self.assertNotEqual(code, 0)
        self.assertIn("No loops here", self.run_it("status")[1])

    def test_a_check_that_never_failed_cannot_close_the_loop(self):
        self.run_it("start", "--goal", "g", "--check", "true")
        code, out = self.run_it("done", "--evidence", "x")
        self.assertNotEqual(code, 0)
        self.assertIn("never failed", out)
        self.assertEqual(self.run_it("done", "--evidence", "x", "--never-failed", "a guard only")[0], 0)

    def test_a_check_that_could_not_run_has_not_failed(self):
        self.run_it("start", "--goal", "g", "--check", "test -f gone && exit 0; no-such-command-here")
        self.write("gone", "")
        self.assertIn("never failed", self.run_it("done", "--evidence", "x")[1])

    def test_prove_tells_a_check_that_looks_from_one_that_does_not(self):
        self.begin()
        self.assertNotEqual(self.run_it("prove", "--broke", "already broken")[0], 0)
        self.write("result", "good\n")
        self.round()
        code, out = self.run_it("prove", "--broke", "something the check cannot see")
        self.assertNotEqual(code, 0)
        self.assertIn("did not notice", out)
        self.write("result", "bad\n")
        self.assertEqual(self.run_it("prove", "--broke", "the result")[0], 0)
        self.assertNotEqual(self.run_it("done", "--evidence", "left it broken")[0], 0)
        self.write("result", "good\n")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_higher_target_is_met_exactly_at_the_target(self):
        self.improve("--target", "20", better="higher")
        self.try_size("19")
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        self.write("size", "20")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_target_hit_by_breaking_the_check_is_not_reached(self):
        self.write("result", "good\n")
        self.improve("--target", "5", "--check", "grep -q good result")
        self.write("result", "bad\n")
        self.assertNotIn("Target reached", self.try_size("5"))

    def test_the_plateau_is_counted_from_the_best_round(self):
        self.improve()
        self.try_size("10")
        self.try_size("10")
        self.assertNotIn("No new best", self.try_size("8") + self.try_size("9"))

    def test_the_score_is_the_last_number_and_only_when_the_measure_worked(self):
        self.improve(start="run 1 of 3: 10")
        self.assertIn("NEW BEST", self.try_size("run 9 of 9: 7"))
        self.run_it("stop", "--reason", "asked", "--note", "x")
        self.run_it("start", "--goal", "g", "--measure", "cat size; test ! -f crashed", "--better", "lower")
        self.write("crashed", "")
        self.assertIn("score: none", self.try_size("0"))

    def test_a_check_that_always_passed_can_be_proved_by_a_break(self):
        self.write("result", "good\n")
        self.run_it("start", "--goal", "g", "--check", "grep -q good result")
        self.write("result", "bad\n")
        self.assertEqual(self.run_it("prove", "--broke", "the result")[0], 0)
        self.assertNotEqual(self.run_it("prove", "--broke", "it is still broken")[0], 0)
        self.write("result", "good\n")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_check_that_cannot_run_did_not_notice_the_break(self):
        self.write("result", "good\n")
        self.run_it("start", "--goal", "g", "--check", "test -f result || no-such-command-here")
        os.remove(os.path.join(self.work, "result"))
        self.assertNotEqual(self.run_it("prove", "--broke", "the result")[0], 0)

    def test_a_lesson_reaches_the_next_loop_until_it_is_dropped(self):
        self.assertNotEqual(self.run_it("lesson", "Restart the server first")[0], 0)
        code, out = self.run_it("lesson", "Restart the server first", "--evidence", "round 4")
        mark = out.split()[-1]
        self.assertIn("Restart the server first", self.begin())
        self.run_it("lesson", "--drop", mark)
        self.assertNotIn("Restart", self.run_it("resume")[1])

    def test_a_lesson_stays_in_its_project_unless_it_holds_everywhere(self):
        self.run_it("lesson", "Only here", "--evidence", "e")
        self.run_it("lesson", "All over", "--evidence", "e", "--everywhere")
        self.work = os.path.join(self.temporary.name, "other")
        os.makedirs(self.work)
        out = self.run_it("lesson")[1]
        self.assertIn("All over", out)
        self.assertNotIn("Only here", out)

    def test_each_harness_holds_its_own_session(self):
        for self.variable in SESSIONS:
            self.begin()
            self.assertIn("still open", self.stop_event())
            self.run_it("stop", "--reason", "asked", "--note", "x")

    def test_without_a_session_name_the_project_is_the_session(self):
        os.makedirs(os.path.join(self.work, ".git"))
        os.makedirs(os.path.join(self.work, "deep"))
        self.write("result", "bad\n")
        self.run_it("start", "--goal", "g", "--check", "grep -q good result", session="")
        top, self.work = self.work, os.path.join(self.work, "deep")
        self.assertEqual(self.round(session="")[0], 0)
        self.work = os.path.join(self.temporary.name, "other")
        os.makedirs(self.work)
        self.assertNotEqual(self.round(session="")[0], 0)

    def test_a_home_that_cannot_be_written_falls_back_to_the_project(self):
        self.write("blocked", "a file, so no folder can be made below it")
        self.home = os.path.join(self.work, "blocked", "home")
        self.begin("--protect", ".")
        out = self.round()[1]
        self.assertIn("round 1", out)
        self.assertNotIn("Changed since the start", out)
        with open(os.path.join(self.work, ".dynamic-loop", ".gitignore")) as file:
            self.assertEqual(file.read(), "*\n")

    def test_the_log_keeps_one_row_for_each_decision(self):
        self.begin()
        self.round("=cmd\tone\ntwo")
        folder = os.path.join(self.home, os.listdir(self.home)[0])
        with open(os.path.join(folder, "log.tsv")) as file:
            rows = [line.rstrip("\n").split("\t") for line in file]
        self.assertEqual(rows[0], ["ts", "phase", "decision", "why", "evidence", "result"])
        self.assertEqual([len(row) for row in rows], [6, 6, 6])
        self.assertEqual(rows[2][2], "'=cmd one two")


if __name__ == "__main__":
    unittest.main()
