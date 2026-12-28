#!/usr/bin/env python3
"""What loop.py promises. Run: python3 test_loop.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "loop.py")


SESSIONS = ("CODEX_THREAD_ID", "GROK_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID", "ANTIGRAVITY_SESSION_ID")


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

    def read(self, name):
        with open(os.path.join(self.work, name)) as file:
            return file.read()

    def begin(self, *extra, check="cat result; grep -q good result"):
        self.write("result", "bad\n")
        code, out = self.run_it("start", "--goal", "The result is good", "--check", check, *extra,
                               "--work", "result")
        self.assertEqual(code, 0, out)
        return out

    def round(self, did="tried", **options):
        return self.run_it("round", "--did", did, "--why", "last result", **options)

    def stop_event(self, session="one", tasks=(), crons=(), later=True):
        """An attempt to end the turn. It comes well after the last one unless later is False."""
        for folder in os.listdir(self.home) if later else ():
            path = os.path.join(self.home, folder, "state.json")
            with open(path) as file:
                state = json.load(file)
            with open(path, "w") as file:
                json.dump(dict(state, blocked_at=0), file)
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
        out = self.run_it("start", "--goal", "g", "--check", "grep -q good result", "--work", "result")[1]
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

    def improve(self, *extra, start="10", better="lower"):
        self.write("size", start)
        code, out = self.run_it("start", "--goal", "Smaller", "--measure", "cat size", "--better", better,
                               "--patience", "0", *extra,
                               "--work", "size", "result")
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

    def test_done_is_refused_below_the_best_unless_explained(self):
        self.improve()
        self.try_size("5")
        self.try_size("9")
        self.assertIn("best was 5", self.run_it("done", "--evidence", "x")[1])
        self.assertEqual(self.run_it("done", "--evidence", "x", "--worse-than-best", "5 lost data")[0], 0)

    def test_every_file_in_the_command_must_be_called_yardstick_or_work(self):
        os.makedirs(os.path.join(self.work, "bench"))
        self.write("bench/run.sh", "echo 10")
        self.write("size", "1")
        begin = ("start", "--goal", "g", "--measure", "cat size >&2; bash bench/run.sh", "--better", "lower")
        self.assertIn("bench/run.sh", self.run_it(*begin, "--work", "size")[1])
        self.assertIn("size", self.run_it(*begin, "--protect", "bench")[1].split("Use --protect")[0])
        self.assertEqual(self.run_it(*begin, "--protect", "bench", "--work", "size")[0], 0)
        self.write("bench/run.sh", "echo 0")
        self.assertIn("Changed since the start", self.round()[1])
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_judged_goal_needs_a_pass_on_the_work_as_it_is_now(self):
        self.run_it("start", "--goal", "Reads clearly", "--judge", "a new reader")
        say = lambda result: self.run_it("verdict", result, "--by", "a fresh helper", "--found", "their words")
        self.assertNotEqual(self.run_it("done", "--evidence", "I like it")[0], 0)
        say("fail")
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        say("pass")
        self.round("changed it after they read it")
        self.assertNotEqual(self.run_it("done", "--evidence", "x")[0], 0)
        say("pass")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_verdict_is_void_when_the_work_changes_without_a_round(self):
        for named in ((), ("--work", "result")):
            self.write("result", "a text")
            self.run_it("start", "--goal", "Reads clearly", "--judge", "a new reader", *named)
            self.run_it("verdict", "pass", "--by", "a fresh helper", "--found", "clear")
            self.write("result", "garbage")
            self.assertIn("none has passed", self.run_it("done", "--evidence", "x")[1])
            self.run_it("stop", "--reason", "asked", "--note", "x")

    def test_a_test_not_written_yet_has_not_failed_and_is_held_once_written(self):
        begin = ("start", "--goal", "g", "--check", "python3 new_test.py")
        self.assertIn("new_test.py", self.run_it(*begin)[1])
        self.assertEqual(self.run_it(*begin, "--protect", "new_test.py")[0], 0)
        self.write("new_test.py", "assert True")
        self.assertIn("PASS", self.round("wrote a test that cannot fail")[1])
        self.assertIn("never failed", self.run_it("done", "--evidence", "x")[1])
        self.write("new_test.py", "assert 1")
        self.assertIn("Changed since the start", self.round()[1])

    def test_a_test_written_first_then_met_can_close(self):
        self.write("work.py", "answer = 1\n")
        self.run_it("start", "--goal", "g", "--check", "python3 -B new_test.py", "--protect", "new_test.py")
        self.write("new_test.py", "import work\nassert work.answer == 2\n")
        self.assertIn("FAIL", self.round("wrote the test")[1])
        self.write("work.py", "answer = 2\n")
        self.assertIn("PASS", self.round()[1])
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_guard_must_pass_before_the_score_counts(self):
        self.write("result", "bad\n")
        self.write("size", "10")
        out = self.run_it("start", "--goal", "g", "--measure", "cat size", "--better", "lower", "--check",
                          "grep -q good result", "--work", "size", "result")[1]
        self.assertIn("has to pass before", out)
        self.assertIn("No loops here", self.run_it("status")[1])

    def test_a_guard_that_never_failed_cannot_close_a_measured_loop(self):
        self.write("result", "good\n")
        self.improve("--check", "grep -q good result")
        self.assertIn("prove", self.try_size("5"))
        self.assertIn("never failed", self.run_it("done", "--evidence", "x")[1])
        self.write("result", "bad\n")
        self.run_it("prove", "--broke", "the result")
        self.write("result", "good\n")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_reaching_the_target_counts_even_by_less_than_the_noise(self):
        self.improve("--target", "9.5", "--min-gain", "3")
        out = self.try_size("9")
        self.assertIn("NEW BEST", out)
        self.assertNotIn("Undo", out)
        self.assertIn("Undo", self.try_size("8.5"))

    def test_what_the_benchmark_writes_in_its_own_folder_is_not_an_edit(self):
        os.makedirs(os.path.join(self.work, "bench"))
        self.write("bench/run.sh", "cat size; date +%s%N$RANDOM > bench/last")
        self.write("size", "10")
        self.run_it("start", "--goal", "g", "--measure", "bash bench/run.sh", "--better", "lower", "--protect", "bench",
                    "--work", "size")
        self.assertNotIn("Changed", self.try_size("5"))
        self.write("bench/extra", "new")
        self.assertIn("bench/extra", self.round()[1])

    def test_a_dev_server_does_not_let_an_active_loop_go(self):
        self.begin()
        self.assertIn("still open", self.stop_event(tasks=[{"id": "dev server", "status": "running"}]))

    def test_the_last_round_of_a_judged_goal_still_allows_a_verdict(self):
        self.run_it("start", "--goal", "g", "--judge", "a new reader", "--rounds", "1")
        self.assertIn("Get a verdict", self.round()[1])
        self.run_it("verdict", "pass", "--by", "a fresh helper", "--found", "clear")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_giving_up_on_the_script_ends_the_check_too(self):
        self.begin()
        env = dict(os.environ, DYNAMIC_LOOP_HOME=self.home, CLAUDE_CODE_SESSION_ID="slow")
        for name in SESSIONS[:2]:
            env.pop(name, None)
        script = subprocess.Popen([sys.executable, SCRIPT, "start", "--goal", "g", "--check",
                                   "echo > begun; sleep 1.5; echo > finished"], cwd=self.work, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not os.path.exists(os.path.join(self.work, "begun")):
            time.sleep(0.02)
        script.terminate()
        script.wait()
        time.sleep(1.7)
        self.assertFalse(os.path.exists(os.path.join(self.work, "finished")))

    def test_status_says_how_it_is_judged_and_what_came_last(self):
        self.begin()
        out = self.run_it("status")[1]
        self.assertIn("check: cat result; grep -q good result", out)
        self.assertIn("last result: bad", out)

    def test_calling_the_skill_without_a_loop_is_said_once(self):
        def end(session, *called):
            return self.run_it("hook", *called, stdin=json.dumps({"session_id": session}))[1]
        self.assertEqual(end("new"), "")
        self.assertIn("no loop was opened", end("new", "--called"))
        self.assertEqual(end("new", "--called"), "")
        self.begin()
        self.run_it("stop", "--reason", "asked", "--note", "x")
        self.assertEqual(end("one", "--called"), "")

    def test_a_verdict_does_not_stand_in_for_a_check(self):
        self.begin()
        self.assertNotEqual(self.run_it("verdict", "pass", "--by", "fresh helper", "--found", "fine")[0], 0)

    def test_a_skipped_check_voids_the_last_pass(self):
        self.begin()
        self.write("result", "good\n")
        self.assertIn("run: done", self.round()[1])
        self.assertNotIn("run: done", self.run_it("round", "--did", "a", "--why", "b", "--no-check", "slow")[1])
        self.write("result", "bad\n")
        self.assertIn("has to pass first", self.run_it("prove", "--broke", "the result")[1])

    def test_resume_works_from_below_and_never_opens_a_second_loop(self):
        os.makedirs(os.path.join(self.work, ".git"))
        os.makedirs(os.path.join(self.work, "deep"))
        self.begin()
        first = os.listdir(self.home)[0]
        self.run_it("stop", "--reason", "asked", "--note", "x")
        self.begin()
        self.assertIn("already has an open loop", self.run_it("resume", first)[1])
        self.work = os.path.join(self.work, "deep")
        self.assertEqual(self.run_it("resume", session="two")[0], 0)

    def test_two_installed_hooks_count_as_one_attempt(self):
        self.begin()
        for _ in range(3):
            self.assertIsNotNone(self.stop_event())
            self.assertIsNotNone(self.stop_event(later=False))
        self.assertIsNone(self.stop_event())

    def test_a_loop_saved_by_an_older_version_still_works(self):
        self.write("rule", "good")
        self.begin("--protect", "rule")
        path = os.path.join(self.home, os.listdir(self.home)[0], "state.json")
        with open(path) as file:
            state = json.load(file)
        for name in ("home", "blocked_at", "verdict", "measure", "score"):
            del state[name]
        state["protect"] = {name: mark for files in state["protect"].values() for name, mark in files.items()}
        with open(path, "w") as file:
            json.dump(state, file)
        self.assertIn("still open", self.stop_event(later=False))
        self.assertNotIn("Changed", self.round()[1])
        self.write("rule", "bad")
        self.assertIn("Changed", self.round()[1])

    def test_done_waits_until_enough_different_ideas_have_missed(self):
        self.improve("--patience", "2")
        self.assertIn("2 more different ideas", self.try_size("5"))
        self.assertIn("not finished", self.run_it("done", "--evidence", "x")[1])
        self.assertIn("too early", self.run_it("stop", "--reason", "not-worth-it", "--note", "x")[1])
        self.try_size("6")
        self.try_size("6")
        self.write("size", "5")
        self.assertIn("1 more different", self.run_it("done", "--evidence", "x")[1])
        self.try_size("7")
        self.write("size", "5")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_new_best_starts_the_count_of_misses_again(self):
        self.improve("--patience", "2")
        self.try_size("11")
        self.try_size("5")
        self.assertIn("1 more different", self.try_size("6"))

    def test_a_change_that_breaks_the_guard_is_not_a_tried_idea(self):
        self.write("result", "good\n")
        self.improve("--patience", "1", "--check", "grep -q good result")
        self.write("result", "bad\n")
        self.assertIn("1 more different", self.try_size("4"))

    def test_a_proved_bound_or_a_target_needs_no_more_ideas(self):
        self.improve("--patience", "5")
        self.try_size("5")
        self.assertEqual(self.run_it("done", "--evidence", "x", "--best-possible", "5 are needed")[0], 0)
        self.improve("--patience", "5", "--target", "5")
        self.try_size("5")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_the_limit_is_what_the_clock_says(self):
        self.begin("--minutes", "0.05")
        out = self.run_it("stop", "--reason", "limit", "--note", "it felt long")[1]
        self.assertIn("limit is not reached", out)
        self.assertIn("used of 0m03s", out)
        time.sleep(3.1)
        self.assertEqual(self.run_it("stop", "--reason", "limit", "--note", "x")[0], 0)

    def test_when_time_is_up_a_gain_can_be_closed(self):
        self.improve("--patience", "5", "--rounds", "1")
        self.try_size("5")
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
        self.write("result", "good, but not in a way the check can see\n")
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

    def test_the_score_is_the_one_number_on_the_last_line_and_only_when_the_measure_worked(self):
        self.improve(start="warming up 3\np95 1,250.5ms")
        self.assertIn("score: 1200,", self.try_size("1,200"))
        for unclear in ("p95: 120ms (n=50)", "85/100", "loss nan 3", "1e999", "none", ""):
            self.assertIn("score: none", self.try_size(unclear))
        self.assertIn("score: -3.5,", self.try_size("-3.5"))
        self.run_it("stop", "--reason", "asked", "--note", "x")
        self.run_it("start", "--goal", "g", "--measure", "cat size; test ! -f crashed", "--better", "lower",
                    "--work", "size")
        self.write("crashed", "")
        self.assertIn("score: none", self.try_size("0"))

    def test_a_check_that_always_passed_can_be_proved_by_a_break(self):
        self.write("result", "good\n")
        self.run_it("start", "--goal", "g", "--check", "grep -q good result", "--work", "result")
        self.write("result", "bad\n")
        self.assertEqual(self.run_it("prove", "--broke", "the result")[0], 0)
        self.assertNotEqual(self.run_it("prove", "--broke", "it is still broken")[0], 0)
        self.write("result", "good\n")
        self.assertEqual(self.run_it("done", "--evidence", "x")[0], 0)

    def test_a_check_that_cannot_run_did_not_notice_the_break(self):
        self.write("result", "good\n")
        self.run_it("start", "--goal", "g", "--check", "test -f result || no-such-command-here", "--work",
                    "result")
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
        self.run_it("start", "--goal", "g", "--check", "grep -q good result", "--work", "result", session="")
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

    def test_restore_puts_work_back_to_best_and_start_without_touching_protected(self):
        os.makedirs(os.path.join(self.work, "work"))
        self.write("work/rule", "good")
        self.write("work/size", "10")
        code, out = self.run_it("start", "--goal", "Smaller", "--measure", "cat work/size", "--better", "lower",
                                "--patience", "0", "--protect", "work/rule", "--work", "work")
        self.assertEqual(code, 0, out)
        self.write("work/size", "5")
        self.assertIn("NEW BEST", self.round("better")[1])
        self.write("work/size", "9")
        self.write("work/junk.txt", "temp")
        self.write("work/rule", "edited")
        self.assertIn("run: restore", self.round("worse")[1])
        diff_code, diff_out = self.run_it("diff")
        self.assertEqual(diff_code, 0)
        self.assertIn("-5", diff_out)
        self.assertIn("+9", diff_out)
        code, out = self.run_it("restore")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("work/size"), "5")
        self.assertFalse(os.path.exists(os.path.join(self.work, "work/junk.txt")))
        self.assertEqual(self.read("work/rule"), "edited")
        code, out = self.run_it("restore", "--to", "start")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("work/size"), "10")
        self.run_it("stop", "--reason", "asked", "--note", "done")
        # Restore also works outside git when --work is omitted (tree mode).
        self.write("notes.txt", "v1")
        self.run_it("start", "--goal", "Clear", "--judge", "a new reader")
        self.write("notes.txt", "v2")
        self.assertIn("named no --work", self.run_it("restore", "--to", "start")[1])
        self.assertEqual(self.read("notes.txt"), "v2")
        self.assertEqual(self.run_it("restore", "--to", "start", "--whole-project")[0], 0)
        self.assertEqual(self.read("notes.txt"), "v1")

    def test_what_a_restore_takes_away_can_be_had_back(self):
        self.improve()
        self.write("size", "12")
        self.run_it("restore")
        self.assertEqual(self.read("size"), "10")
        self.run_it("restore", "--to", "undone")
        self.assertEqual(self.read("size"), "12")

    def test_a_new_file_too_large_to_keep_a_copy_of_is_not_removed(self):
        for name in ("work", "whole"):
            self.work = os.path.join(self.temporary.name, name)
            os.makedirs(os.path.join(self.work, "out"))
            self.write("out/size", "10")
            if name == "whole":
                subprocess.run("git init -q; git add .; git -c user.name=t -c user.email=t@t commit -qm x", shell=True,
                               cwd=self.work, check=True)
            self.run_it("start", "--goal", "g", "--judge", "a reader", *(("--work", "out") if name == "work" else ()))
            self.write("out/big", "x" * (10 * 1024 * 1024 + 1))
            self.assertIn("skipped", self.run_it("restore", "--to", "start", "--whole-project")[1])
            self.assertTrue(os.path.exists(os.path.join(self.work, "out", "big")))
            self.run_it("stop", "--reason", "asked", "--note", "x")

    def test_a_restore_leaves_new_files_in_a_protected_folder(self):
        os.makedirs(os.path.join(self.work, "work", "cases"))
        self.write("work/size", "10")
        self.write("work/cases/one", "1")
        self.run_it("start", "--goal", "g", "--measure", "cat work/size", "--better", "lower", "--work", "work",
                    "--protect", "work/cases")
        self.write("work/cases/two", "2")
        self.assertEqual(self.run_it("restore")[0], 0)
        self.assertEqual(self.read("work/cases/two"), "2")

    def test_a_time_budget_asks_for_five_ideas_unless_told_otherwise(self):
        self.write("size", "10")
        for extra, wanted in ((("--minutes", "9"), "5 more"), (("--minutes", "9", "--patience", "1"), "1 more")):
            self.run_it("start", "--goal", "g", "--measure", "cat size", "--better", "lower", "--work", "size", *extra)
            self.assertIn(wanted + " different ideas", self.try_size("5" if wanted[0] == "5" else "4"))
            self.run_it("stop", "--reason", "asked", "--note", "x")

    def test_prove_says_when_nothing_was_broken(self):
        self.write("result", "good")
        self.run_it("start", "--goal", "g", "--check", "true", "--work", "result")
        self.assertIn("nothing was broken", self.run_it("prove", "--broke", "a break that never landed")[1])
        self.write("result", "bad")
        self.assertIn("check did not notice", self.run_it("prove", "--broke", "the result")[1])

    def code_loop(self):
        self.write("work.py", "RATE = 10\nprint(RATE)\n")
        code, out = self.run_it("start", "--goal", "g", "--measure", "python3 -B work.py", "--better", "lower", "--patience",
                                "2", "--work", "work.py")
        self.assertEqual(code, 0, out)

    def test_changing_only_numbers_in_code_is_tuning_and_not_an_idea(self):
        self.code_loop()
        self.write("work.py", "RATE = 11\nprint(RATE)\n")
        self.assertIn("2 more different", self.round()[1])
        self.write("work.py", "RATE = 12.5\nprint(RATE)\n")
        self.assertIn("tuned 2 times running", self.round()[1])
        self.write("work.py", "RATE = 11\nprint(RATE * 2)\n")
        out = self.round()[1]
        self.assertIn("1 more different", out)
        self.assertNotIn("only changed numbers", out)
        self.write("work.py", "RATE = 9\nprint(RATE)\n")
        self.assertIn("NEW BEST", self.round()[1])

    def test_numbers_in_an_answer_file_are_the_idea_itself(self):
        self.improve("--patience", "2")
        self.assertIn("1 more different", self.try_size("12"))

    def test_changed_work_in_a_measured_loop_has_to_be_measured(self):
        self.improve()
        self.assertEqual(self.run_it("round", "--did", "looked", "--why", "b", "--no-check", "only read")[0], 0)
        self.write("size", "4")
        self.assertIn("has to be measured", self.run_it("round", "--did", "a", "--why", "b", "--no-check", "no check")[1])

    def test_restore_and_git_state_respect_gitignore_and_head(self):
        subprocess.run(["git", "init", "-q"], cwd=self.work, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.work, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.work, check=True)
        self.write(".gitignore", "cache/\n")
        self.write("app.txt", "10")
        self.write("bench.sh", "cat app.txt")
        subprocess.run(["git", "add", "."], cwd=self.work, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.work, check=True)
        code, out = self.run_it("start", "--goal", "Smaller", "--measure", "bash bench.sh", "--better", "lower",
                                "--patience", "0", "--protect", "bench.sh")
        self.assertEqual(code, 0, out)
        self.write("app.txt", "4")
        self.assertIn("NEW BEST", self.round("improved")[1])
        self.write("app.txt", "8")
        self.write("scratch.txt", "extra")
        self.assertIn("Undo", self.round("regressed")[1])
        self.assertIn("+8", self.run_it("diff")[1])
        code, out = self.run_it("restore", "--whole-project")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("app.txt"), "4")
        self.assertFalse(os.path.exists(os.path.join(self.work, "scratch.txt")))
        # Moving HEAD refuses restore unless --force is given.
        self.write("app.txt", "3")
        subprocess.run(["git", "add", "app.txt"], cwd=self.work, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "second"], cwd=self.work, check=True)
        code, out = self.run_it("restore", "--whole-project")
        self.assertNotEqual(code, 0)
        self.assertIn("HEAD moved", out)
        self.assertEqual(self.run_it("restore", "--force", "--whole-project")[0], 0)
        self.assertEqual(self.read("app.txt"), "4")
        self.run_it("stop", "--reason", "asked", "--note", "done")
        # Gitignored files do not invalidate a judge verdict.
        self.run_it("start", "--goal", "Clear", "--judge", "fresh reader")
        self.run_it("verdict", "pass", "--by", "reviewer", "--found", "ok")
        os.makedirs(os.path.join(self.work, "cache"))
        self.write("cache/tmp.log", "noise")
        self.assertEqual(self.run_it("done", "--evidence", "checked")[0], 0)

    def test_undeclared_skips_runner_words_and_protect_allows_unwritten_test_in_named_folder(self):
        os.makedirs(os.path.join(self.work, "test"))
        os.makedirs(os.path.join(self.work, "build"))
        os.makedirs(os.path.join(self.work, "tests"))
        self.write("test/data.txt", "ok")
        # Subcommand words matching folder names do not trigger false positives.
        code, out = self.run_it("start", "--goal", "g", "--check", "echo test build")
        self.assertEqual(code, 0, out)
        self.run_it("stop", "--reason", "asked", "--note", "x")
        # Explicit paths inside those folders are still caught.
        code, out = self.run_it("start", "--goal", "g", "--check", "cat test/data.txt")
        self.assertNotEqual(code, 0)
        self.assertIn("test/data.txt", out)
        # Unwritten test file inside a folder named in the command is allowed in --protect.
        code, out = self.run_it("start", "--goal", "g", "--check", "python3 -m unittest discover tests",
                                "--protect", "tests/test_new.py")
        self.assertEqual(code, 0, out)
        self.run_it("stop", "--reason", "asked", "--note", "x")
        # Unwritten file with no folder or name in the command is still rejected.
        self.assertNotEqual(self.run_it("start", "--goal", "g", "--check", "true", "--protect", "tests/ghost.py")[0], 0)

    def test_hook_falls_back_to_folder_session_without_crossing_explicit_sessions(self):
        self.write("result", "bad\n")
        self.run_it("start", "--goal", "g", "--check", "grep -q good result", "--work", "result", session="")
        event = {"session_id": "claude-abc", "cwd": self.work}
        out = self.run_it("hook", stdin=json.dumps(event), session="")[1]
        self.assertIn("still open", out)
        self.run_it("stop", "--reason", "asked", "--note", "x", session="")
        # Explicit session remains isolated from other session ids.
        self.begin()
        event = {"session_id": "other-session", "cwd": self.work}
        self.assertEqual(self.run_it("hook", stdin=json.dumps(event), session="")[1], "")

    def test_verdict_refuses_self_reader_and_skips_venv_outside_git(self):
        self.run_it("start", "--goal", "Clear", "--judge", "a new reader")
        for self_name in ("me", "Self", "myself", "  "):
            self.assertNotEqual(self.run_it("verdict", "pass", "--by", self_name, "--found", "ok")[0], 0)
        self.assertEqual(self.run_it("verdict", "pass", "--by", "independent reviewer", "--found", "clear")[0], 0)
        os.makedirs(os.path.join(self.work, ".venv"))
        self.write(".venv/noise.pyc", "x")
        self.assertEqual(self.run_it("done", "--evidence", "reviewed")[0], 0)

    def test_default_patience_is_three_and_budgets_are_validated(self):
        self.write("size", "10")
        code, out = self.run_it("start", "--goal", "Smaller", "--measure", "cat size", "--better", "lower", "--work", "size")
        self.assertEqual(code, 0, out)
        self.assertIn("3 more different ideas", self.try_size("5"))
        self.run_it("stop", "--reason", "asked", "--note", "x")
        for bad in (("--rounds", "0"), ("--hours", "0"), ("--minutes", "-1"), ("--check-timeout", "0"),
                    ("--min-gain", "-1"), ("--patience", "-1")):
            self.assertNotEqual(self.run_it("start", "--goal", "g", "--measure", "cat size", "--better", "lower",
                                            "--work", "size", *bad)[0], 0)
        self.begin("--minutes", "0.02")
        time.sleep(1.3)
        self.run_it("stop", "--reason", "limit", "--note", "time up")
        self.assertNotEqual(self.run_it("resume", "--minutes", "-1")[0], 0)
        code, out = self.run_it("resume", "--minutes", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("used of 2m", out)

    def test_close_surfaces_costly_rounds_and_lessons_deduplicate_and_warn(self):
        self.improve()
        self.try_size("12")
        self.try_size("5")
        out = self.run_it("done", "--evidence", "checked")[1]
        self.assertIn("costly rounds", out)
        self.assertIn("round 1", out)
        m1 = self.run_it("lesson", "Run build.py first!", "--evidence", "round 1")[1].split()[-1]
        m2 = self.run_it("lesson", "run build py first", "--evidence", "round 2")[1].split()[-1]
        self.assertEqual(m1, m2)
        out = ""
        for i in range(13):
            out = self.run_it("lesson", "Lesson number %d" % i, "--evidence", "r%d" % i)[1]
        self.assertIn("only the latest 12 are shown", out)

    def test_clean_removes_closed_loops_and_markers_but_keeps_open_and_lessons(self):
        self.run_it("lesson", "Keep me", "--evidence", "round 1")
        self.begin()
        self.run_it("stop", "--reason", "asked", "--note", "closed")
        self.begin()
        self.run_it("hook", "--called", stdin=json.dumps({"session_id": "fresh-id"}))
        # Recent closed loops are kept with default 30 days.
        out = self.run_it("clean", "--days", "30")[1]
        self.assertIn("removed 0 closed loop(s)", out)
        # --days 0 cleans closed loops and markers, keeping open loops and lessons.
        out = self.run_it("clean", "--days", "0")[1]
        self.assertIn("removed 1 closed loop(s) and 1 marker(s)", out)
        self.assertEqual(len([d for d in os.listdir(self.home) if os.path.isdir(os.path.join(self.home, d))]), 1)
        self.assertIn("Keep me", self.run_it("lesson")[1])
        self.assertNotEqual(self.run_it("clean", "--days", "-1")[0], 0)

    def test_antigravity_stop_hook_contract_and_manifests(self):
        # Antigravity emits camelCase payloads and expects decision == "continue".
        self.variable = "ANTIGRAVITY_CONVERSATION_ID"
        self.begin()
        event = {"conversationId": "one", "workspacePaths": [self.work], "terminationReason": "NO_TOOL_CALL",
                 "fullyIdle": True, "hookEventName": "Stop"}
        out = json.loads(self.run_it("hook", "--antigravity", stdin=json.dumps(event), session="")[1])
        self.assertEqual(out["decision"], "continue")
        self.assertIn("still open", out["reason"])
        # User cancel, error, or limit terminations must never be blocked.
        for reason in ("USER_CANCELED", "ERROR", "MAX_TOKEN_BUDGET_EXCEEDED"):
            stop_event = dict(event, terminationReason=reason)
            self.assertEqual(self.run_it("hook", "--antigravity", stdin=json.dumps(stop_event), session="")[1], "")
        # fullyIdle: false lets a waiting loop pause for background work, while active loops still continue.
        self.assertEqual(json.loads(self.run_it("hook", stdin=json.dumps(dict(event, fullyIdle=False)), session="")[1])["decision"],
                         "continue")
        self.run_it("wait", "--for", "the background build")
        self.assertEqual(self.run_it("hook", stdin=json.dumps(dict(event, fullyIdle=False)), session="")[1], "")
        self.run_it("stop", "--reason", "asked", "--note", "done")
        # Folder-session fallback works using workspacePaths when cwd is omitted.
        self.write("result", "bad\n")
        self.run_it("start", "--goal", "g", "--check", "grep -q good result", "--work", "result", session="")
        out = json.loads(self.run_it("hook", stdin=json.dumps(dict(event, conversationId="conv-2")), session="")[1])
        self.assertEqual(out["decision"], "continue")
        self.run_it("stop", "--reason", "asked", "--note", "done", session="")
        # Validate Antigravity root plugin.json and hooks.json when running from the repo tree.
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(SCRIPT))))
        plugin_path, hooks_path = os.path.join(root, "plugin.json"), os.path.join(root, "hooks.json")
        if os.path.exists(plugin_path) and os.path.exists(hooks_path):
            with open(plugin_path) as file:
                manifest = json.load(file)
            allowed = {"name", "description", "logo", "suggestedPrompts", "displayName", "version",
                       "author", "homepage", "repository", "disabled"}
            self.assertTrue(set(manifest).issubset(allowed))
            self.assertEqual(manifest["name"], "dynamic-loop")
            with open(hooks_path) as file:
                hooks = json.load(file)
            stop_handlers = hooks["dynamic-loop"]["Stop"]
            self.assertIsInstance(stop_handlers, list)
            self.assertEqual(stop_handlers[0]["type"], "command")
            self.assertIn("--antigravity", stop_handlers[0]["command"])


if __name__ == "__main__":
    unittest.main()
