#!/usr/bin/env python3
"""Keeps the facts of a dynamic loop: the check, the score, the rounds, the limits, the lessons and the log.

The model decides what to do. This file decides whether the check passed, whether the score is a new best,
whether results repeat, whether a limit is reached and whether the turn may end. Standard library only,
Python 3.8 or later, macOS, Linux or WSL.
"""
import argparse
import glob
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HOME = os.environ.get("DYNAMIC_LOOP_HOME") or os.path.expanduser("~/.dynamic-loop")
OPEN = ("active", "waiting")
# How often the turn may try to end with no new round before it is let go, so a session is never trapped.
MAX_BLOCKS = 3
TAIL = 12
LESSONS_SHOWN = 12
# Two installed copies of the hook answer the same attempt to end the turn within this many seconds.
SAME_ATTEMPT = 2
# What a loop saved by an older version does not have yet.
DEFAULTS = {"measure": "", "better": "", "target": None, "min_gain": 0, "baseline": None, "best": None, "best_round": 0,
            "score": None, "seen_failing": False, "proved": 0, "verdict": "", "blocked_at": 0, "work": [], "read": "", "outputs": []}
# A command that names a program not written yet is about to be judged by it.
PROGRAM = re.compile(r"\.(py|js|ts|jsx|tsx|mjs|cjs|rb|go|rs|java|kt|swift|sh|php|c|cc|cpp|cs|ex|exs|lua|pl|sql)$")
SKIPPED_FOLDERS = {"__pycache__", ".pytest_cache", ".dynamic-loop", ".git", "node_modules"}
# Each harness names the session in its own variable. Codex comes first because it is often started from another one.
SESSION_VARIABLES = ("CODEX_THREAD_ID", "GROK_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


def now():
    return int(time.time())


def stamp(seconds=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds or now()))


def fail(message):
    sys.exit("dynamic-loop: " + message)


# State ---------------------------------------------------------------------------------------------------------------

def project(path=None):
    """The top of the repository, or the folder itself outside one."""
    here = top = os.path.realpath(path or os.getcwd())
    while not os.path.exists(os.path.join(top, ".git")):
        if os.path.dirname(top) == top:
            return here
        top = os.path.dirname(top)
    return top


def homes():
    """Where loops may be kept. A sandbox such as Codex's lets a command write in the project but not in the home."""
    return [HOME, os.path.join(project(), ".dynamic-loop")]


def writable_home():
    for home in homes():
        try:
            os.makedirs(home, exist_ok=True)
            with tempfile.TemporaryFile(dir=home):
                pass
        except OSError:
            continue
        if home != HOME:
            with open(os.path.join(home, ".gitignore"), "w") as file:
                file.write("*\n")
        return home
    fail("cannot write to %s. Set DYNAMIC_LOOP_HOME to a folder this command may write to." % " or ".join(homes()))


def folder(loop):
    return os.path.join(loop["home"], loop["id"])


def save(loop):
    path = os.path.join(folder(loop), "state.json")
    with open(path + ".tmp", "w") as file:
        json.dump(loop, file, indent=1)
    os.replace(path + ".tmp", path)


def loops():
    found = []
    for path in [path for home in homes() for path in glob.glob(os.path.join(home, "*", "state.json"))]:
        try:
            with open(path) as file:
                loop = json.load(file)
            loop["protect"] = {path: before if isinstance(before, dict) else {path: before}
                               for path, before in loop["protect"].items()}
            found.append({"home": os.path.dirname(os.path.dirname(path)), **DEFAULTS, **loop})
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda loop: loop["started"], reverse=True)


def session():
    """Which conversation this is. A harness that does not say gets one open loop for each project."""
    return next((os.environ[name] for name in SESSION_VARIABLES if os.environ.get(name)), "folder:" + project())


def current():
    for loop in loops():
        if loop["status"] in OPEN and loop["session"] == session():
            return loop
    fail("no open loop in this session. Use start, or resume.")


def log(loop, phase, decision, why, evidence, result):
    """One row in the show-me-your-work format, so either tool can read the file."""
    path = os.path.join(folder(loop), "log.tsv")
    new = not os.path.exists(path)
    cells = [re.sub(r"[\t\r\n]+", " ", str(cell)).strip() for cell in (phase, decision, why, evidence, result)]
    cells = ["'" + cell if cell[:1] in ("=", "+", "-", "@") else cell for cell in cells]
    with open(path, "a") as file:
        if new:
            file.write("ts\tphase\tdecision\twhy\tevidence\tresult\n")
        file.write("\t".join([stamp()] + cells) + "\n")


# The check -----------------------------------------------------------------------------------------------------------

def digest(path):
    try:
        with open(path, "rb") as file:
            return hashlib.sha256(file.read()).hexdigest()
    except OSError:
        return "missing"


def snapshot(path):
    """The hash of a file, or of every file below a folder. Empty when there is nothing there yet."""
    if not os.path.isdir(path):
        return {path: digest(path)} if os.path.exists(path) else {}
    found = {}
    for base, folders, files in os.walk(path):
        folders[:] = [name for name in folders if name not in SKIPPED_FOLDERS]
        found.update({os.path.join(base, name): digest(os.path.join(base, name)) for name in files})
    return found


def differences(before, after):
    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


def state_of_work(loop):
    """One mark for the work as it is now: the --work files, or the whole project when none were named."""
    seen = {}
    for path in loop["work"] or [project(loop["cwd"])]:
        seen.update(snapshot(path))
    return hashlib.sha256(json.dumps(sorted(seen.items())).encode()).hexdigest()


def undeclared(cwd, commands, declared):
    """The files a command names that nobody has said are the yardstick or the work."""
    found = []
    for word in re.findall(r"[^\s'\"`;|&()<>=,]+", " ".join(commands)):
        word = word.split("::")[0]
        full = os.path.realpath(os.path.join(cwd, word))
        inside = full.startswith(os.path.realpath(cwd) + os.sep)
        covered = any(full == one or full.startswith(one + os.sep) for one in declared)
        if inside and (os.path.exists(full) or PROGRAM.search(word)) and not covered and word not in found:
            found.append(word)
    return found


def missing(loop):
    return [path for path, before in loop["protect"].items() if not before]


def changed(loop):
    """What moved in the protected files, leaving out what the command itself writes."""
    return [name for path, before in loop["protect"].items() for name in differences(before, snapshot(path))
            if name not in loop["outputs"]]


def adopt(loop):
    """A yardstick written during the loop is held from the first time it is used."""
    for path in missing(loop):
        loop["protect"][path] = snapshot(path)
        if loop["protect"][path]:
            print("%s is there now, so it is protected from here on." % path)


def fingerprint(code, text):
    """The same failure gets the same mark, though its times, addresses and temporary paths differ."""
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    text = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d\S*|\b\d\d:\d\d:\d\d\b", "<time>", text)
    text = re.sub(r"\b\d+(\.\d+)?\s*(ms|s|sec|secs|seconds|min|minutes)\b", "<duration>", text)
    text = re.sub(r"0x[0-9a-fA-F]+", "<address>", text)
    text = re.sub(r"(/private)?/(tmp|var/folders)/\S+", "<temporary>", text)
    return hashlib.sha256(("%s\n%s" % (code, text)).encode()).hexdigest()


def execute(loop, command, name):
    """Runs a command in the loop's folder, keeps all it printed and returns how it ended, its text and where that is."""
    process = subprocess.Popen(["/bin/bash", "-c", command], cwd=loop["cwd"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        raw, _ = process.communicate(timeout=loop["check_timeout"])
        code = process.returncode
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        raw, _ = process.communicate()
        code = "timeout after %ss" % loop["check_timeout"]
    except BaseException:
        # Whoever ran this script gave up on it. Do not leave the command running behind their back.
        os.killpg(process.pid, signal.SIGKILL)
        raise
    text = raw.decode("utf-8", "replace")
    path = os.path.join(folder(loop), name + ".txt")
    with open(path, "w") as file:
        file.write(text)
    return code, text, path


def show(code, text, path):
    lines = [line for line in text.splitlines() if line.strip()]
    print("check: %s" % ("PASS" if code == 0 else "FAIL (exit %s)" % code))
    for line in lines[-TAIL:]:
        print("  | " + line[:200])
    if len(lines) > TAIL:
        print("  all %d lines: %s" % (len(lines), path))
    if code in (126, 127):
        print("The command itself could not run. That says nothing about the goal. Fix the check first.")
    return lines[-1].strip()[:160] if lines else "no output, %s" % ("passed" if code == 0 else "failed")


def run_check(loop, label):
    """Runs the check and returns whether it passed. Prints what a person would want to see of it."""
    adopt(loop)
    code, text, path = execute(loop, loop["check"], "check-" + label)
    mark = fingerprint(code, text)
    # Only a round is an attempt. The runs at the start, on resume and at the end change nothing in between.
    if label.isdigit() and label != "0":
        loop["same"] = loop["same"] + 1 if mark == loop["mark"] else 1
    broke = loop["passed"] and code != 0
    loop["mark"], loop["passed"] = mark, code == 0
    # A test that is not written yet, or a command that cannot run, has not failed at anything.
    loop["seen_failing"] = loop["seen_failing"] or not (code in (0, 126, 127) or missing(loop))
    loop["last_line"] = show(code, text, path)
    if broke:
        print("This passed the last time it ran. What you just did, or something outside, broke it.")
    return code == 0


# The score -----------------------------------------------------------------------------------------------------------

def beats(loop, score, other):
    """Better by more than the noise the user allowed for."""
    gain = score - other if loop["better"] == "higher" else other - score
    return gain > loop["min_gain"]


def on_target(loop, score):
    if loop["target"] is None:
        return beats(loop, score, loop["baseline"])
    return score >= loop["target"] if loop["better"] == "higher" else score <= loop["target"]


def read_score(line):
    """The one number on the line. With none, or with several to choose from, there is no score: a guess could be wrong."""
    numbers = re.findall(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?", line)
    if len(numbers) != 1 or re.search(r"\b(nan|inf|infinity)\b", line, re.I):
        return None
    score = float(numbers[0].replace(",", ""))
    return score if math.isfinite(score) else None


def run_measure(loop, label):
    """The number on the last line the command prints, or None when it failed or that line is not clear."""
    code, text, path = execute(loop, loop["measure"], "measure-" + label)
    lines = [line for line in text.splitlines() if line.strip()]
    score = read_score(lines[-1]) if lines and code == 0 else None
    if score is None:
        print("score: none (exit %s). The last line has to hold exactly one number. It was: %s\n  all of it: %s"
              % (code, lines[-1].strip()[:160] if lines else "empty", path))
    return score


def judge_score(loop, label):
    """Runs the measure after a round and says whether to keep the change. Only a new best is worth building on."""
    guarded = loop["passed"] or not loop["check"]
    score = run_measure(loop, label)
    loop["score"] = score
    hit = score is not None and loop["target"] is not None and on_target(loop, score) and not on_target(loop, loop["best"])
    if score is not None and guarded and (hit or beats(loop, score, loop["best"])):
        print("score: %g, NEW BEST (was %g, started at %g). Keep it, and save this state so you can return to it."
              % (score, loop["best"], loop["baseline"]))
        loop["best"], loop["best_round"] = score, loop["rounds"]
        return "new best %g" % score
    if score is not None:
        why = "the check fails, so it does not count" if not guarded else "not better than the best"
        print("score: %g, %s (best %g in round %d, started at %g). Undo this round in full."
              % (score, why, loop["best"], loop["best_round"], loop["baseline"]))
    return "undo: score %s, best %g" % ("none" if score is None else "%g" % score, loop["best"])


def warn_changed(loop):
    files = changed(loop)
    if files:
        print("Changed since the start: %s. The check may no longer mean what it did." % ", ".join(files))
    return files


# Limits --------------------------------------------------------------------------------------------------------------

def spent(loop):
    return loop["rounds"] >= loop["max_rounds"] or now() >= loop["deadline"]


def progress(loop):
    took = (now() - loop["started"]) // 60
    allowed = (loop["deadline"] - loop["started"]) // 60
    return "round %d of at most %d, %dh%02dm of at most %dh%02dm" % (
        loop["rounds"], loop["max_rounds"], took // 60, took % 60, allowed // 60, allowed % 60)


def reached(loop):
    """Whether the last results meet the goal."""
    if loop["judge"] and loop["verdict"] != "pass":
        return False
    if loop["measure"]:
        return (loop["passed"] or not loop["check"]) and loop["score"] is not None and on_target(loop, loop["score"])
    return loop["passed"] or not loop["check"]


def advise_proof(loop):
    if loop["check"] and loop["passed"] and not loop["proved"]:
        print("Would this check notice if the work were wrong? Break the work on purpose, run: prove --broke "
              "\"what you broke\", then put it back.")


def advise_score(loop):
    stale = loop["rounds"] - loop["best_round"]
    if stale == 0:
        advise_proof(loop)
    if loop["target"] is not None and reached(loop):
        print("Target reached. Look at the real thing yourself, then run: done --evidence \"what you looked at\"")
    elif stale >= 6:
        print("No new best in %d rounds. Get a fresh reader or a different kind of idea. If none is left, go back to "
              "the best state and close the loop." % stale)
    elif stale >= 3:
        print("No new best in %d rounds. Stop tuning the same thing. Find out where the score is really lost." % stale)


def advise(loop):
    if loop["measure"]:
        advise_score(loop)
    elif loop["passed"]:
        advise_proof(loop)
        print("Now look at the real thing yourself, then run: done --evidence \"what you looked at\"")
    elif loop["same"] >= 4:
        print("Same result %d times running. More of this kind of move will not help. Get a fresh reader, change the "
              "tool, or decide it cannot be reached and stop." % loop["same"])
    elif loop["same"] >= 2:
        print("Same result %d times running. Before another fix, write down what the attempts assumed and test that."
              % loop["same"])
    advise_limit(loop)


def advise_limit(loop):
    if spent(loop) and not reached(loop):
        print("LIMIT REACHED. Do not start another round. %sRun: stop --reason limit --note \"where it stands\""
              % ("Get a verdict on the work as it is. If it passes, run done. If not: " if loop["judge"] else ""))


# Lessons -------------------------------------------------------------------------------------------------------------

def read_lessons(home):
    try:
        with open(os.path.join(home, "lessons.json")) as file:
            return json.load(file)
    except (OSError, ValueError):
        return []


def write_lessons(home, lessons):
    path = os.path.join(home, "lessons.json")
    with open(path + ".tmp", "w") as file:
        json.dump(lessons, file, indent=1)
    os.replace(path + ".tmp", path)


def show_lessons():
    """What earlier loops in this project learned, so that this one starts ahead of them."""
    known = [lesson for home in homes() for lesson in read_lessons(home) if lesson["project"] in ("*", project())]
    known.sort(key=lambda lesson: lesson["when"])
    if known:
        print("lessons from earlier loops (drop one that turns out wrong: lesson --drop ID):")
    for lesson in known[-LESSONS_SHOWN:]:
        print("  %s  %s  [%s]" % (lesson["id"], lesson["text"], lesson["evidence"]))
    return known


def lesson(args):
    if args.drop:
        dropped = False
        for home in homes():
            before = read_lessons(home)
            after = [one for one in before if one["id"] != args.drop]
            if after != before:
                write_lessons(home, after)
                dropped = True
        if not dropped:
            fail("no lesson %s." % args.drop)
        print("dropped %s" % args.drop)
    elif args.text:
        if not args.evidence:
            fail("a lesson needs --evidence: the round, file or number that taught it. Without one it is a guess.")
        home = writable_home()
        where = "*" if args.everywhere else project()
        mark = hashlib.sha256((where + args.text).encode()).hexdigest()[:6]
        kept = [one for one in read_lessons(home) if one["id"] != mark]
        write_lessons(home, kept + [{"id": mark, "project": where, "text": " ".join(args.text.split()),
                                     "evidence": " ".join(args.evidence.split()), "when": now()}])
        print("kept %s" % mark)
    elif not show_lessons():
        print("No lessons here yet.")


# Commands ------------------------------------------------------------------------------------------------------------

def judged_by(loop):
    return "; ".join("%s: %s" % (name, loop[name]) for name in ("check", "measure", "judge") if loop[name])


def start(args):
    for loop in loops():
        if loop["session"] == session() and loop["status"] in OPEN:
            fail("this session already has an open loop: %s (%s). Go on with it, or finish it with done or stop."
                 % (loop["id"], loop["goal"]))
    if not (args.check or args.measure or args.judge):
        fail("give --check, a command that passes only when the goal is met, --measure, a command that prints a "
             "number to improve, or --judge, what a fresh reader looks at.")
    if args.measure and not args.better:
        fail("--measure needs --better higher or --better lower.")
    if not args.measure and (args.better or args.target is not None or args.min_gain):
        fail("--better, --target and --min-gain only mean something with --measure.")
    cwd = os.path.abspath(args.cwd)
    protect = {}
    for path in args.protect:
        full = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
        protect[full] = snapshot(full)
        if not protect[full] and os.path.basename(path) not in args.check + args.measure:
            fail("--protect %s does not exist, and the command does not name it." % path)
    work = [os.path.realpath(os.path.join(cwd, os.path.expanduser(path))) for path in args.work]
    unclear = undeclared(cwd, [args.check, args.measure], list(protect) + work)
    if unclear:
        fail("say what each file in the command is: %s. Use --protect for what defines success, such as a test or a "
             "benchmark, and --work for what the loop is there to change." % ", ".join(unclear))
    slug = "-".join(re.findall(r"[a-z0-9]+", args.goal.lower())[:6]) or "loop"
    loop = {
        **DEFAULTS, "home": writable_home(), "measure": args.measure, "better": args.better, "target": args.target,
        "min_gain": args.min_gain,
        "id": "%s-%s-%d" % (time.strftime("%Y%m%d-%H%M%S"), slug[:48], os.getpid()), "goal": args.goal,
        "check": args.check, "judge": args.judge, "cwd": cwd, "session": session(), "status": "active", "note": "",
        "started": now(), "deadline": now() + int(args.hours * 3600), "max_rounds": args.rounds, "rounds": 0,
        "check_timeout": args.check_timeout, "protect": protect, "work": work, "mark": "", "same": 0, "passed": False,
        "last_line": "", "waiting_for": "", "blocks": 0,
    }
    os.makedirs(folder(loop))
    print("loop: %s\nlog:  %s" % (loop["id"], os.path.join(folder(loop), "log.tsv")))
    show_lessons()
    for path in missing(loop):
        print("%s is not written yet. It is protected as soon as it is, and failing without it proves nothing." % path)
    if not protect and not args.judge:
        print("Nothing is protected. If a file decides what passes, stop and start again with --protect.")
    result = "judged by a reader"
    if loop["check"]:
        if run_check(loop, "0") and not loop["measure"]:
            print("It passes before any work. Either the goal is already met or this check does not measure it. "
                  "Find out which before round 1.")
        result = ("pass" if loop["passed"] else "fail") + ": " + loop["last_line"]
        if loop["measure"] and not loop["passed"]:
            shutil.rmtree(folder(loop))
            fail("the check guards what must not break, so it has to pass before the score counts. Make it pass first, "
                 "in a loop of its own if that takes one.")
    if loop["measure"]:
        score = run_measure(loop, "0")
        if score is None:
            shutil.rmtree(folder(loop))
            fail("the measure must work before the loop starts. It has to exit 0 and end with a number.")
        loop["baseline"] = loop["best"] = loop["score"] = score
        print("score: %g to start from, %s is better" % (score, loop["better"]))
        result = "score %g" % score
    loop["outputs"] = changed(loop)
    if loop["outputs"]:
        print("The command writes these itself, so they are not protected: %s" % ", ".join(loop["outputs"]))
    save(loop)
    log(loop, "start", args.goal, "asked for", judged_by(loop), result)


def round_(args):
    loop = current()
    if spent(loop):
        fail("the limit is reached (%s). Run stop --reason limit." % progress(loop))
    loop["rounds"] += 1
    loop["status"], loop["waiting_for"], loop["blocks"], loop["verdict"] = "active", "", 0, ""
    print(progress(loop))
    if (loop["check"] or loop["measure"]) and not args.no_check:
        if loop["check"]:
            run_check(loop, str(loop["rounds"]))
            result = ("pass" if loop["passed"] else "fail") + ": " + loop["last_line"]
        if loop["measure"]:
            result = loop["last_line"] = judge_score(loop, str(loop["rounds"]))
        warn_changed(loop)
        advise(loop)
    else:
        # The work moved and nobody looked, so an earlier pass says nothing about it now.
        loop["passed"], loop["score"] = False, None
        result = "check not run: " + args.no_check if args.no_check else "recorded"
        if not (loop["check"] or loop["measure"]) and loop["rounds"] % 4 == 0:
            print("No command measures this one. Have a fresh reader judge it against: %s" % loop["judge"])
        advise_limit(loop)
    save(loop)
    log(loop, "round %d" % loop["rounds"], args.did, args.why, args.evidence, result)


def prove(args):
    """Shows that the check can fail for the right reason: the work is broken on purpose and the check must notice."""
    loop = current()
    if not loop["check"]:
        fail("this loop has no check to prove.")
    if not loop["passed"]:
        fail("the check has to pass first. A check that already fails would seem to notice anything.")
    code, text, path = execute(loop, loop["check"], "prove-%d" % (loop["proved"] + 1))
    show(code, text, path)
    if code in (0, 126, 127):
        log(loop, "prove", "broke: " + args.broke, "does the check notice", path, "NOT noticed")
        fail("the check did not notice (%s). It does not test that. Put the work back, then make the check test the "
             "real behaviour." % args.broke)
    loop["proved"] += 1
    loop["seen_failing"] = True
    # The broken state is the one on disk now, so nothing may count as passing until it is put back and run again.
    loop["passed"], loop["last_line"] = False, "the check noticed the break. Put the work back"
    save(loop)
    log(loop, "prove", "broke: " + args.broke, "does the check notice", path, "noticed")
    print("The check noticed. Read the failure: it should be about what you broke. Now put the work back.")


def verdict(args):
    """What a reader who did not do the work says about it as it is now. The next round makes it void."""
    loop = current()
    if not loop["judge"]:
        fail("this loop has no --judge.")
    loop["verdict"], loop["read"] = args.result, state_of_work(loop)
    save(loop)
    log(loop, "verdict", args.result, "read by " + args.by, "", args.found)
    print("%s, by %s" % (args.result, args.by))


def wait(args):
    loop = current()
    # What it shows while something runs is not the result of an attempt.
    loop["same"] = 0
    loop["status"], loop["waiting_for"], loop["blocks"] = "waiting", args.waiting_for, 0
    save(loop)
    log(loop, "wait", "waiting for " + args.waiting_for, "nothing else useful to do now", "", "open")
    print("Waiting for %s. End the turn once something is set to wake you." % args.waiting_for)


def close(loop, status, note):
    loop["status"], loop["note"], loop["waiting_for"] = status, note, ""
    save(loop)
    log(loop, "end", status, note, "", loop["last_line"])
    print("%s after %s\nlog: %s" % (status, progress(loop), os.path.join(folder(loop), "log.tsv")))
    if loop["measure"]:
        print("score: started at %g, best %g in round %d" % (loop["baseline"], loop["best"], loop["best_round"]))
    print("What did this run learn that would have saved rounds? Keep it for the next loop: lesson \"...\" "
          "--evidence \"...\"")


def done(args):
    loop = current()
    if loop["check"] and not run_check(loop, "done"):
        save(loop)
        fail("the check does not pass, so this is not done. Go on, or use stop and say why.")
    if loop["measure"]:
        loop["score"] = run_measure(loop, "done")
        if not reached(loop):
            save(loop)
            fail("the score is %s and that does not meet the goal (%s), so this is not done. Go on, or use stop and "
                 "say why." % (loop["score"], "better than %g" % loop["baseline"] if loop["target"] is None
                               else "target %g" % loop["target"]))
        if beats(loop, loop["best"], loop["score"]) and not args.worse_than_best:
            save(loop)
            fail("the score is now %g but the best was %g in round %d. Go back to that state. If the number moves by "
                 "itself or this one is better for another reason, pass --worse-than-best \"why\" and say so in the "
                 "report." % (loop["score"], loop["best"], loop["best_round"]))
        loop["last_line"] = "score %g" % loop["score"]
    if loop["check"] and not loop["seen_failing"] and not args.never_failed:
        save(loop)
        fail("this check has never failed, so its pass proves nothing. Break the work on purpose and run prove, or "
             "pass --never-failed \"why that is right\" and say so in the report.")
    if loop["judge"] and (loop["verdict"] != "pass" or loop["read"] != state_of_work(loop)):
        save(loop)
        fail("this goal is judged by a reader, and none has passed the work as it is now. Give it to a fresh one, then "
             "run: verdict pass|fail --by \"who\" --found \"what they said\"")
    files = warn_changed(loop)
    if files and not args.check_changed:
        save(loop)
        fail("the files that define the check changed. Put them back, or pass --check-changed \"why\" and say so in "
             "the report.")
    if files:
        args.evidence += " | CHECK CHANGED: " + args.check_changed
    if args.worse_than_best:
        args.evidence += " | WORSE THAN THE BEST: " + args.worse_than_best
    if args.never_failed:
        args.evidence += " | CHECK NEVER FAILED: " + args.never_failed
    close(loop, "done", args.evidence)


def stop(args):
    loop = current()
    close(loop, "stopped: " + args.reason, args.note)


def resume(args):
    mine = [loop for loop in loops() if loop["status"] != "done"
            and (loop["id"] == args.id if args.id else project(loop["cwd"]) == project(args.cwd))]
    if not mine:
        fail("no unfinished loop %s. status --all lists every loop." % (args.id or "in this folder"))
    if len(mine) > 1 and not args.id:
        print("More than one is unfinished here. This is the newest. The others:")
        for other in mine[1:6]:
            print("  %s  %s  %s" % (other["id"], other["status"], other["goal"]))
    loop = mine[0]
    other = next((one for one in loops() if one["status"] in OPEN and one["session"] == session()
                  and one["id"] != loop["id"]), None)
    if other:
        fail("this session already has an open loop: %s (%s). Finish it with done or stop first."
             % (other["id"], other["goal"]))
    if loop["status"] in OPEN and loop["session"] != session():
        print("It was open in another session (%s). That session loses it now." % loop["session"])
    loop["session"], loop["status"], loop["waiting_for"], loop["blocks"] = session(), "active", "", 0
    if args.rounds:
        loop["max_rounds"] = loop["rounds"] + args.rounds
    if args.hours:
        loop["deadline"] = now() + int(args.hours * 3600)
    print("loop: %s\ngoal: %s\n%s" % (loop["id"], loop["goal"], progress(loop)))
    show_lessons()
    print("log so far:")
    with open(os.path.join(folder(loop), "log.tsv")) as file:
        for row in file.read().splitlines()[1:][-15:]:
            print("  " + " | ".join(row.split("\t")[1:]))
    if loop["check"]:
        run_check(loop, "resume")
        warn_changed(loop)
    if loop["measure"]:
        loop["score"] = run_measure(loop, "resume")
        print("score: %s now, best %g in round %d, started at %g"
              % (loop["score"], loop["best"], loop["best_round"], loop["baseline"]))
    advise(loop)
    save(loop)
    log(loop, "start", "picked up again", "resume", session(), loop["last_line"])


def status(args):
    shown = [loop for loop in loops() if args.all or loop["session"] == session() or project(loop["cwd"]) == project()]
    for loop in shown[:20]:
        print("%s  %s\n  %s\n  %s\n  %s\n  last result: %s\n  log: %s" % (
            loop["id"], loop["status"], loop["goal"], judged_by(loop), progress(loop), loop["last_line"] or "none",
            os.path.join(folder(loop), "log.tsv")))
    if not shown:
        print("No loops here.")


def ask_for_a_loop(name):
    """The skill was called and the turn is ending without a loop. Say so once in a session, then leave it."""
    path = os.path.join(writable_home(), "asked-" + hashlib.sha256(name.encode()).hexdigest()[:16])
    if not os.path.exists(path):
        with open(path, "w"):
            pass
        print(json.dumps({"decision": "block", "reason": (
            "dynamic-loop: the user called this skill, but no loop was opened, so nothing here is proven. Open one now "
            "with loop.py start and a check or measure of the real goal. Then see whether the work can still be made "
            "better, and close it with done or stop. If the user only asked for a status or an answer, end the turn.")}))


def hook(args):
    """The Stop hook. Holds the turn open only while this session's loop has work it could do now."""
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if os.path.isdir(event.get("cwd") or ""):
        os.chdir(event["cwd"])
    mine = [loop for loop in loops() if loop["session"] == event.get("session_id")]
    loop = next((loop for loop in mine if loop["status"] in OPEN), None)
    if not loop:
        if args.called and not mine and event.get("session_id"):
            ask_for_a_loop(event["session_id"])
        return
    wakes = [task for task in event.get("background_tasks") or [] if task.get("status") == "running"]
    wakes += event.get("session_crons") or []
    # Something running in the background, such as a dev server, only matters to a loop that said it is waiting.
    if spent(loop) or (wakes and loop["status"] == "waiting"):
        return
    if time.time() - loop["blocked_at"] > SAME_ATTEMPT:
        loop["blocks"] += 1
        loop["blocked_at"] = time.time()
        save(loop)
    # A wait nobody can see from here may still be real, such as a pull request watch. Say so once, then trust it.
    if loop["blocks"] > (1 if loop["status"] == "waiting" else MAX_BLOCKS):
        return
    if loop["status"] == "waiting":
        reason = ("The loop is waiting for %s, but nothing in this session is set to wake you. Start a background "
                  "command that ends when it happens, or schedule a wake. If something outside will wake you, end the "
                  "turn again." % loop["waiting_for"])
    else:
        reason = ("The loop is still open. Goal: %s. %s. Last result: %s. Run the next round, or close it: done if the "
                  "check passes, stop with a reason if it cannot go on or the user asked you to stop, wait if "
                  "something else has to finish first." % (loop["goal"], progress(loop), loop["last_line"] or "none"))
    print(json.dumps({"decision": "block", "reason": "dynamic-loop: " + reason}))


def main():
    parser = argparse.ArgumentParser(prog="loop.py", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    one = commands.add_parser("start", help="open a loop and run its check once")
    one.add_argument("--goal", required=True, help="what will be true at the end, in one sentence")
    one.add_argument("--check", default="", help="a command that exits 0 only when the goal is met")
    one.add_argument("--measure", default="", help="a command whose last line holds the number to improve")
    one.add_argument("--better", choices=["higher", "lower"], default="", help="which way the number should move")
    one.add_argument("--target", type=float, help="the number that is good enough. Without it, any real gain counts")
    one.add_argument("--min-gain", type=float, default=0, help="a gain this small is noise (0)")
    one.add_argument("--judge", default="", help="with no such command: what a fresh reader looks at")
    one.add_argument("--protect", nargs="+", default=[], help="files or folders that define success")
    one.add_argument("--work", nargs="+", default=[], help="files or folders the loop is there to change")
    one.add_argument("--rounds", type=int, default=30, help="most rounds before it must stop (30)")
    one.add_argument("--hours", type=float, default=8, help="most hours before it must stop (8)")
    one.add_argument("--check-timeout", type=int, default=900, help="seconds the check may take (900)")
    one.add_argument("--cwd", default=os.getcwd(), help="where the check runs")
    one.set_defaults(run=start)

    one = commands.add_parser("round", help="record what you did, run the check, get advice")
    one.add_argument("--did", required=True, help="the one thing this round did")
    one.add_argument("--why", required=True, help="what the last result showed that led to it")
    one.add_argument("--evidence", default="", help="a path, commit or file:line that proves it")
    one.add_argument("--no-check", default="", metavar="WHY", help="skip the check this round, and why")
    one.set_defaults(run=round_)

    one = commands.add_parser("prove", help="after breaking the work on purpose: the check must notice")
    one.add_argument("--broke", required=True, help="what you broke")
    one.set_defaults(run=prove)

    one = commands.add_parser("verdict", help="for --judge: what a fresh reader says about the work as it is now")
    one.add_argument("result", choices=["pass", "fail"])
    one.add_argument("--by", required=True, help="who read it. Not whoever did the work")
    one.add_argument("--found", required=True, help="what they said, in their words")
    one.set_defaults(run=verdict)

    one = commands.add_parser("lesson", help="keep, list or drop what later loops here should know")
    one.add_argument("text", nargs="?", default="")
    one.add_argument("--evidence", default="", help="the round, file or number that taught it")
    one.add_argument("--everywhere", action="store_true", help="it holds in every project, not only this one")
    one.add_argument("--drop", default="", metavar="ID")
    one.set_defaults(run=lesson)

    one = commands.add_parser("wait", help="let the turn end until something wakes you")
    one.add_argument("--for", dest="waiting_for", required=True)
    one.set_defaults(run=wait)

    one = commands.add_parser("done", help="close it as met: runs the check again and refuses if it fails")
    one.add_argument("--evidence", required=True, help="the real thing you looked at and what you saw")
    one.add_argument("--check-changed", default="", metavar="WHY", help="why the check's own files had to change")
    one.add_argument("--worse-than-best", default="", metavar="WHY", help="why not to go back to the best score")
    one.add_argument("--never-failed", default="", metavar="WHY", help="why a check that never failed still counts")
    one.set_defaults(run=done)

    one = commands.add_parser("stop", help="close it without meeting the goal")
    one.add_argument("--reason", required=True, choices=["needs-user", "unreachable", "not-worth-it", "limit", "asked"])
    one.add_argument("--note", required=True, help="where it stands and what would unblock it")
    one.set_defaults(run=stop)

    one = commands.add_parser("resume", help="pick up an unfinished loop in this session")
    one.add_argument("id", nargs="?", default="")
    one.add_argument("--rounds", type=int, default=0, help="allow this many more rounds")
    one.add_argument("--hours", type=float, default=0, help="allow this many more hours from now")
    one.add_argument("--cwd", default=os.getcwd())
    one.set_defaults(run=resume)

    one = commands.add_parser("status", help="loops in this folder or session")
    one.add_argument("--all", action="store_true")
    one.set_defaults(run=status)

    one = commands.add_parser("hook", help="the Stop hook, called by the harness")
    one.add_argument("--called", action="store_true", help="this session called the skill, so it should have a loop")
    one.set_defaults(run=hook)

    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("dynamic-loop: stopped before the command ended. Nothing recorded."))
    try:
        args.run(args)
    except PermissionError as error:
        fail("not allowed to write %s. Let this command write there, or set DYNAMIC_LOOP_HOME." % error.filename)


if __name__ == "__main__":
    main()
