#!/usr/bin/env python3
"""Tests the tests: breaks a copy of loop.py in one way at a time and lists every break that test_loop.py misses.

    python3 evals/sabotage.py
"""
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "dynamic-loop", "scripts")
# The code as it is, and the code broken.
BREAKS = [
    ('if args.called and not mine and event', 'if not mine and event'),
    ('if args.called and not mine and event', 'if args.called and event'),
    ('    if not os.path.exists(path):\n        with open(path, "w"):', '    if True:\n        with open(path, "w"):'),
    ('return gain > loop["min_gain"]',
     'return gain >= loop["min_gain"]'),
    ('return gain > loop["min_gain"]',
     'return gain > 0'),
    ('if loop["better"] == "higher" else other - score',
     'if loop["better"] == "lower" else other - score'),
    ('score >= loop["target"] if',
     'score > loop["target"] if'),
    ('else score <= loop["target"]',
     'else score < loop["target"]'),
    ('score >= loop["target"] if loop["better"] == "higher"',
     'score >= loop["target"] if loop["better"] == "lower"'),
    ('guarded = loop["passed"] or not loop["check"]',
     'guarded = True'),
    ('loop["best"], loop["best_round"] = score, loop["rounds"]',
     'loop["best"] = score'),
    ('if lines and code == 0 else None',
     'if lines else None'),
    ('if code in (0, 126, 127):\n        log',
     'if code in (0,):\n        log'),
    ('    if not loop["passed"]:\n        fail("the check has to pass first',
     '    if False:\n        fail("the check has to pass first'),
    ('loop["seen_failing"] and not args.never_failed',
     'loop["seen_failing"] and False'),
    ('loop["proved"] += 1\n    loop["seen_failing"] = True',
     'loop["proved"] += 1'),
    ('if not reached(loop):\n            save',
     'if False:\n            save'),
    ('if lesson["project"] in ("*", project())',
     'if True'),
    ('if lesson["project"] in ("*", project())',
     'if lesson["project"] == project()'),
    ('        if not args.evidence:\n            fail("a lesson',
     '        if False:\n            fail("a lesson'),
    ('"folder:" + project()',
     '"folder:"'),
    ('"folder:" + project()',
     '"folder:" + os.getcwd()'),
    ('return [HOME, os.path.join(project(), ".dynamic-loop")]',
     'return [HOME]'),
    ('else MAX_BLOCKS):',
     'else 99):'),
    ('if files and not args.check_changed:',
     'if False:'),
    ('if loop["check"] and not run_check(loop, "done"):',
     'if loop["check"] and False:'),
    ('(loop["passed"] or not loop["check"]) and loop["score"]',
     'loop["score"]'),
    ('return score >= loop',
     'return True or score >= loop'),
    ('text = re.sub(r"(/private)?/(tmp',
     'text = text or re.sub(r"(/private)?/(tmp'),
    ('elif stale >= 3:',
     'elif stale >= 2:'),
    ('if spent(loop) and not reached(loop):',
     'if spent(loop):'),
    ('loop["passed"], loop["last_line"] = False, "the check',
     'loop["last_line"] = "the check'),
    ('if len(numbers) != 1 or',
     'if not numbers or'),
    ('or re.search(r"\\b(nan|inf|infinity)\\b", line, re.I)',
     ''),
    ('if math.isfinite(score) else None',
     ''),
    ('.replace(",", "")',
     ''),
    ('if unclear:\n',
     'if False:\n'),
    ('covered = any(full == one or full.startswith(one + os.sep) for one in declared)',
     'covered = full in declared'),
    ('"active", "", 0, ""\n    print(progress',
     '"active", "", 0, loop["verdict"]\n    print(progress'),
    ('loop["passed"], loop["score"] = False, None',
     'pass'),
    ('and not args.worse_than_best:',
     'and False:'),
    ('project(loop["cwd"]) == project(args.cwd)',
     'loop["cwd"] == os.path.abspath(args.cwd)'),
    ('    if other:\n',
     '    if False:\n'),
    ('if time.time() - loop["blocked_at"] > SAME_ATTEMPT:',
     'if True:'),
    ('**DEFAULTS, **loop}',
     '**loop}'),
    ('    if not loop["judge"]:\n        fail',
     '    if False:\n        fail'),
    ('not (code in (0, 126, 127) or missing(loop))',
     'not (code in (0,) or missing(loop))'),
    ('not (code in (0, 126, 127) or missing(loop))',
     'code not in (0, 126, 127)'),
    ('".dynamic-loop", ".git"',
     '".git"'),
    ('if spent(loop) or (wakes and loop["status"] == "waiting"):',
     'if spent(loop) or wakes:'),
    ('if spent(loop) or (wakes and loop["status"] == "waiting"):',
     'if wakes and loop["status"] == "waiting":'),
    ('if spent(loop) or (wakes and loop["status"] == "waiting"):',
     'if spent(loop):'),
    ('(loop["verdict"] != "pass" or loop["read"] != state_of_work(loop))',
     'loop["verdict"] != "pass"'),
    ('(loop["verdict"] != "pass" or loop["read"] != state_of_work(loop))',
     'loop["read"] != state_of_work(loop)'),
    ('loop["work"] or [project(loop["cwd"])]',
     'loop["work"]'),
    ('or PROGRAM.search(word)',
     ''),
    ('            if name not in loop["outputs"]]',
     '            ]'),
    ('        loop["protect"][path] = snapshot(path)\n',
     '        pass\n'),
    ('(hit or beats(loop, score, loop["best"]))',
     'beats(loop, score, loop["best"])'),
    ('and not on_target(loop, loop["best"])',
     ''),
    ('if loop["measure"] and not loop["passed"]:',
     'if False:'),
    ('    if loop["check"] and not loop["seen',
     '    if loop["check"] and not loop["measure"] and not loop["seen'),
    ('    if stale == 0:\n        advise_proof(loop)\n',
     ''),
    ('if loop["judge"] else ""))',
     'if False else ""))'),
    ('        os.killpg(process.pid, signal.SIGKILL)\n        raise',
     '        raise'),
    ('judged_by(loop), progress(loop), loop["last_line"] or "none",',
     '"", progress(loop), "",'),
    ('if isinstance(before, dict) else {path: before}',
     ''),
]


def missed(change):
    before, after = change
    with open(os.path.join(SCRIPTS, "loop.py")) as file:
        source = file.read()
    if source.count(before) != 1:
        return "out of date, found %d times: %r" % (source.count(before), before)
    folder = tempfile.mkdtemp()
    try:
        with open(os.path.join(folder, "loop.py"), "w") as file:
            file.write(source.replace(before, after))
        shutil.copy(os.path.join(SCRIPTS, "test_loop.py"), folder)
        ran = subprocess.run([sys.executable, "-B", "-m", "unittest", "-f", "test_loop"], cwd=folder, capture_output=True)
        return None if ran.returncode else "missed: %r -> %r" % change
    finally:
        shutil.rmtree(folder)


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as pool:
        problems = [problem for problem in pool.map(missed, BREAKS) if problem]
    print("\n".join(problems + ["%d breaks, %d not caught" % (len(BREAKS), len(problems))]))
    sys.exit(bool(problems))
