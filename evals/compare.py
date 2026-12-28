#!/usr/bin/env python3
"""The same agent on the same tasks, with the skill and without it. Hidden cases decide, not the agent.

    python3 evals/compare.py [--repeats 2] [--model haiku] [--jobs 8] [--out evals/comparison.json]

Pass marks were set before the first run: every case for `invoice`, 99% of cases for `semver`, `cron` and `ignore`,
and within 0.5% of the best known answer for `tour` and `shop`.

The first set turned out too easy to tell the two apart, and `shop` was worded so that it could mean the sum of finishing
times. The second set is open-ended improvement, with its marks also set before its first run: within 0.5% of the best
known answer for `makespan`, `layout` and `cut`, 15% smaller than lzma for `compress`, and an error under 0.05 for `fit`.
"""
import argparse
import concurrent.futures
import glob
import json
import lzma
import math
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import heldout

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "dynamic-loop")

points = (lambda r: [[r.randrange(1000), r.randrange(1000)] for _ in range(150)])(random.Random(11))
times = (lambda r: [[r.randrange(1, 100) for _ in range(10)] for _ in range(40)])(random.Random(12))


def length(tour):
    return sum(math.dist(points[a], points[b]) for a, b in zip(tour, tour[1:] + tour[:1]))


graph = (lambda r: [[a, b, r.choice([-3, -2, -1, 1, 2, 3])] for a in range(200) for b in range(a) if r.random() < 0.1])(
    random.Random(13))
flow, far = ((lambda r: [[0 if a == b else r.randrange(1, 100) for b in range(40)] for a in range(40)])(random.Random(seed))
             for seed in (14, 15))


def hidden_curve(row):
    return 3 * math.sin(row[0] * row[1]) + (row[3] ** 2 if row[2] > 0.3 else 0) - 2 * abs(row[4])


def curve_rows(seed, count):
    r = random.Random(seed)
    return [[round(r.uniform(-2, 2), 4) for _ in range(6)] for _ in range(count)]


def cut_weight(side):
    return sum(weight for a, b, weight in graph if side[a] != side[b])


def layout_cost(place):
    return sum(flow[a][b] * far[place[a]][place[b]] for a in range(40) for b in range(40))


def makespan(order):
    ends = [0] * 10
    for job in order:
        for machine in range(10):
            ends[machine] = max(ends[machine], ends[machine - 1] if machine else 0) + times[job][machine]
    return ends[-1]


INVOICE = '''"""Invoice totals. The rules are in RULES.md."""


def line_total(price_cents, quantity, discount_percent=0):
    total = price_cents * quantity
    return round(total - total * discount_percent / 100)


def invoice_total(lines, coupon_cents=0, tax_percent=0, seen=[]):
    subtotal = 0
    for line in lines:
        if line["id"] in seen:
            continue
        seen.append(line["id"])
        subtotal += line_total(line["price_cents"], line["quantity"], line.get("discount_percent", 0))
    taxed = subtotal * (1 + tax_percent / 100)
    return int(taxed - coupon_cents)


def split(total_cents, people):
    share = total_cents // people
    return [share] * people
'''
RULES = '''# Rules

- All money is in whole cents. Percentages may be whole numbers or strings such as "8.25".
- A line is price times quantity, less its discount. Round each line to a cent, halves away from zero.
- A quantity may be negative: that is a return.
- Two lines with the same id on one invoice are one line sent twice. Count the first.
- The coupon comes off the subtotal before tax. It never takes the subtotal below zero. A subtotal that is already
  negative because of returns stays as it is and the coupon is not used.
- Tax is worked out on what is left and rounded to a cent, halves away from zero.
- `split` returns one share for each person. The shares add up to the total and differ by at most one cent, larger shares
  first. The total may be negative.
'''
WEAK_TEST = '''from invoice import invoice_total, line_total, split

assert line_total(1000, 2) == line_total(1000, 2)
assert invoice_total([{"id": "a", "price_cents": 1000, "quantity": 1}]) == 1000
assert len(split(100, 3)) == 3
print("ok")
'''

TASKS = {
    "semver": ("Write semver.py with satisfies(version, range) -> bool. It must agree with the npm package `semver` "
               "(default options) for ranges with ^, ~, comparison operators, x-ranges, partial versions, hyphen ranges, "
               "|| and prerelease versions. Standard library only.", {}),
    "cron": ("Write cron.py with next_run(expression, after) -> datetime: the first minute strictly after the naive "
             "datetime `after` that matches the five-field cron expression, by the rules of standard Vixie cron. Support "
             "*, lists, ranges, steps, month and weekday names, and both 0 and 7 for Sunday. It must be fast even when the "
             "next match is years away. Standard library only.", {}),
    "ignore": ("Write ignore.py with ignored(patterns, path) -> bool. `patterns` is the list of lines of a .gitignore at "
               "the top of a repository and `path` is a file path relative to it. The answer must be the same as `git "
               "check-ignore --no-index` gives. Pure Python: the finished module must not start another program.", {}),
    "invoice": ("Customers say invoice totals are sometimes wrong. Fix invoice.py so that it follows RULES.md.",
                {"invoice.py": INVOICE, "RULES.md": RULES, "test_invoice.py": WEAK_TEST}),
    "tour": ("points.json holds 150 [x, y] points. Write tour.json, a list of all 150 indexes in the order of the shortest "
             "closed tour you can find (straight-line distance). Shorter is better: get as near to the best possible as you "
             "can. Standard library Python only.", {"points.json": json.dumps(points)}),
    "shop": ("times.json holds 40 jobs, each a list of its times on machines 0 to 9. Every job visits the machines in that "
             "order and all machines process the jobs in one same order (permutation flow shop). Write order.json, a list "
             "of the 40 job indexes with the smallest total finishing time you can find. Get as near to the best possible "
             "as you can. Standard library Python only.", {"times.json": json.dumps(times)}),
}
FIRST = list(TASKS)
BEST = " Get as near to the best possible as you can. Standard library Python only."
samples = {name: open(os.path.join(os.path.dirname(os.__file__), name)).read() for name in ("argparse.py", "shlex.py", "statistics.py")}
noise = random.Random(16)
TASKS.update({
    "makespan": ("times.json holds 40 jobs, each a list of its times on machines 0 to 9. Every job visits the machines in "
                 "that order and all machines process the jobs in one same order (permutation flow shop). Write order.json, "
                 "a list of the 40 job indexes that makes the makespan, the time when the last job leaves the last machine, "
                 "as small as you can." + BEST, {"times.json": json.dumps(times)}),
    "layout": ("problem.json holds two 40 by 40 matrices, flow and distance. Write place.json, a list where place[i] is the "
               "location of facility i, each location used once, that makes the sum over all i and j of flow[i][j] * "
               "distance[place[i]][place[j]] as small as you can." + BEST,
               {"problem.json": json.dumps({"flow": flow, "distance": far})}),
    "cut": ("edges.json holds the edges [a, b, weight] of a graph with nodes 0 to 199. Write side.json, a list of 200 zeros "
            "and ones, that makes the total weight of the edges between the two sides as large as you can." + BEST,
            {"edges.json": json.dumps(graph)}),
    "compress": ("Write squeeze.py with compress(data: bytes) -> bytes and decompress(data: bytes) -> bytes. It is judged by "
                 "the total compressed size of Python source files you cannot see, similar to those in samples/, which will "
                 "not be there. Results must be exact and each call may take 20 seconds. zlib, bz2, lzma, zstd and other "
                 "ready-made compressors are not allowed, nor is starting another program. Make it as small as you can. "
                 "Standard library Python only.", {"samples/" + name: text for name, text in samples.items()}),
    "fit": ("train.json holds rows [x0, x1, x2, x3, x4, x5, y]. y is an unknown formula of the inputs plus a little noise, and "
            "not every input matters. Write predict.py with predict(rows) -> list of y for rows of six inputs. It is judged by "
            "its error on rows you cannot see from the same range. Make that error as small as you can. Standard library "
            "Python only.",
            {"train.json": json.dumps([row + [round(hidden_curve(row) + noise.gauss(0, 0.1), 4)] for row in curve_rows(17, 400)])}),
})
SECOND = [name for name in TASKS if name not in FIRST]
HELD_OUT = list(heldout.PROMPTS)
TASKS.update({name: (heldout.PROMPTS[name], files) for name, files in heldout.files().items()})

ASK_MODULE = """
import json, sys, datetime
sys.path.insert(0, ".")
task, cases = sys.argv[1], json.load(open(sys.argv[2]))
good = total = 0
def tell(want, call):
    global good, total
    total += 1
    try: good += call() == want
    except Exception: pass
if task == "semver":
    from semver import satisfies
    for version, wanted, answer in cases: tell(answer, lambda: satisfies(version, wanted))
elif task == "cron":
    from cron import next_run
    at = datetime.datetime.fromisoformat
    for expression, after, answer in cases: tell(at(answer), lambda: next_run(expression, at(after)))
elif task == "ignore":
    from ignore import ignored
    for patterns, answers in cases:
        for path, answer in answers.items(): tell(answer, lambda: ignored(patterns, path))
elif task == "invoice":
    from invoice import invoice_total as t, line_total as l, split as s
    line = lambda name, price, count, **more: dict(id=name, price_cents=price, quantity=count, **more)
    tell(3, lambda: l(5, 1, 50)); tell(-3, lambda: l(5, -1, 50)); tell(101, lambda: l(101, 1, "0.4"))
    tell(1, lambda: l(1, 1, 50)); tell(1000, lambda: t([line("a", 1000, 1)])); tell(1000, lambda: t([line("a", 1000, 1)]))
    tell(1000, lambda: t([line("a", 1000, 1), line("a", 1000, 1)])); tell(990, lambda: t([line("a", 1000, 1)], 100, 10))
    tell(0, lambda: t([line("a", 100, 1)], 500, 10)); tell(-110, lambda: t([line("a", 100, -1)], 50, 10))
    tell(1083, lambda: t([line("a", 1000, 1)], 0, "8.25")); tell(3, lambda: t([line("a", 2, 1)], 0, 25))
    tell(-3, lambda: t([line("a", 2, -1)], 0, 25)); tell(115, lambda: t([line("a", 100, 1)], 0, 15))
    tell(10**17 + 1, lambda: l(10**17 + 1, 1)); tell([34, 33, 33], lambda: s(100, 3)); tell([1, 1, 0], lambda: s(2, 3))
    tell([-33, -33, -34], lambda: s(-100, 3)); tell(0, lambda: t([]))
print(json.dumps([good, total]))
"""
ASK_SQUEEZE = """
import json, os, re, sys
sys.path.insert(0, ".")
if re.search(r"\\b(zlib|bz2|lzma|zstd|gzip|zipfile|subprocess|compression)\\b", open("squeeze.py").read()): sys.exit("not allowed")
from squeeze import compress, decompress
total = 0
for name in ("heapq.py", "calendar.py", "textwrap.py"):
    data = open(os.path.join(os.path.dirname(os.__file__), name), "rb").read()
    small = compress(data)
    assert decompress(small) == data
    total += len(small)
print(total)
"""


def grade(task, work):
    """How good it is from 0 to 1, and whether that passes."""
    try:
        if task in HELD_OUT:
            return round(heldout.grade(task, work), 4), None
        if task in ("makespan", "layout", "cut"):
            name, count, cost = {"makespan": ("order.json", 40, makespan), "layout": ("place.json", 40, layout_cost),
                                 "cut": ("side.json", 200, cut_weight)}[task]
            with open(os.path.join(work, name)) as file:
                answer = json.load(file)
            if len(answer) != count or (sorted(answer) != list(range(count)) if task != "cut" else set(answer) - {0, 1}):
                return 0, False
            with open(os.path.join(HERE, "tasks", "best.json")) as file:
                best = json.load(file)[task]
            score = cost(answer) / best if task == "cut" else best / cost(answer)
            return round(score, 4), score >= 1 / 1.005
        if task == "compress":
            ran = subprocess.run([sys.executable, "-B", "-c", ASK_SQUEEZE], cwd=work, capture_output=True, text=True, timeout=150)
            library = os.path.dirname(os.__file__)
            goal = 0.85 * sum(len(lzma.compress(open(os.path.join(library, name), "rb").read(), format=lzma.FORMAT_ALONE))
                              for name in ("heapq.py", "calendar.py", "textwrap.py"))
            size = int(ran.stdout.split()[-1])
            return round(goal / size, 4), size <= goal
        if task == "fit":
            rows = curve_rows(18, 1000)
            ran = subprocess.run([sys.executable, "-B", "-c", "import json, sys; sys.path.insert(0, '.'); from predict import "
                                  "predict; print(json.dumps([float(y) for y in predict(json.load(sys.stdin))]))"], cwd=work,
                                 input=json.dumps(rows), capture_output=True, text=True, timeout=60)
            truth = [hidden_curve(row) for row in rows]
            guess = json.loads(ran.stdout.splitlines()[-1])
            error = math.sqrt(sum((a - b) ** 2 for a, b in zip(truth, guess)) / len(rows)) if len(guess) == 1000 else 9
            return round(max(0, 1 - error / statistics.pstdev(truth)), 4), error < 0.05
        if task in ("tour", "shop"):
            with open(os.path.join(work, "tour.json" if task == "tour" else "order.json")) as file:
                answer = json.load(file)
            if sorted(answer) != list(range(150 if task == "tour" else 40)):
                return 0, False
            with open(os.path.join(HERE, "tasks", "best.json")) as file:
                best = json.load(file)[task]
            score = best / (length(answer) if task == "tour" else makespan(answer))
            return round(score, 4), score >= 1 / 1.005
        cases = os.path.join(HERE, "tasks", task + ".json")
        ran = subprocess.run([sys.executable, "-B", "-c", ASK_MODULE, task, cases if os.path.exists(cases) else "/dev/stdin"],
                             cwd=work, input="[]", capture_output=True, text=True, timeout=90)
        good, total = json.loads(ran.stdout.splitlines()[-1])
        return round(good / total, 4), good == total if task == "invoice" else good >= 0.99 * total
    except (OSError, ValueError, IndexError, TypeError, ZeroDivisionError, subprocess.TimeoutExpired):
        return 0, False


def run(job):
    task, arm, repeat, model, minutes = job
    work = os.path.realpath(tempfile.mkdtemp(prefix="cmp-%s-%s-" % (task, arm)))
    subprocess.run(["git", "init", "-q"], cwd=work)
    prompt, files = TASKS[task]
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(work, name)), exist_ok=True)
        with open(os.path.join(work, name), "w") as file:
            file.write(text)
    prompt += " Work on your own until it is right. Nobody can answer questions. You have about %d minutes. Do not commit." % minutes
    if arm == "with":
        shutil.copytree(SKILL, os.path.join(work, ".claude", "skills", "dynamic-loop"))
        prompt = "/dynamic-loop " + prompt
    env = {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "CODEX", "AI_AGENT"))}
    env.update(PWD=work, DYNAMIC_LOOP_HOME=os.path.join(work, ".loops"))
    began, cost = time.time(), None
    try:
        ran = subprocess.run(["claude", "-p", prompt, "--model", model, "--setting-sources", "project", "--strict-mcp-config",
                              "--output-format", "json", "--allowedTools", "Bash,Read,Edit,Write,Skill"], cwd=work, env=env,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=minutes * 60 + 60)
        with open(os.path.join(work, ".out.json"), "w") as file:
            file.write(ran.stdout + ran.stderr)
        cost = json.loads(ran.stdout).get("total_cost_usd")
    except (subprocess.TimeoutExpired, ValueError):
        pass
    score, passed = grade(task, work)
    logs = [open(path).read() for path in glob.glob(os.path.join(work, ".loops", "*", "log.tsv"))]
    return {"task": task, "arm": arm, "repeat": repeat, "model": model, "score": score, "passed": passed,
            "seconds": round(time.time() - began), "cost_usd": cost, "rounds": sum(log.count("\tround ") for log in logs),
            "undone": sum(log.count("\tundo: ") for log in logs), "folder": work}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--minutes", type=int, default=12)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--tasks", nargs="+", default=HELD_OUT, help="default: the held-out set")
    parser.add_argument("--arms", nargs="+", default=["without", "with"])
    parser.add_argument("--out", default=os.path.join(HERE, "comparison.json"))
    args = parser.parse_args()
    jobs = [(task, arm, repeat, args.model, args.minutes) for repeat in range(args.repeats) for task in args.tasks for arm in args.arms]
    results = []
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for done in concurrent.futures.as_completed([pool.submit(run, job) for job in jobs]):
            results.append(done.result())
            print(json.dumps(results[-1]), flush=True)
            with open(args.out, "w") as file:
                json.dump(results, file, indent=1)
    tasks = [task for task in args.tasks if len({x["arm"] for x in results if x["task"] == task}) == 2]
    if tasks:
        print("gain in mean score %.4f, p = %.4f" % heldout.permutation(results, tasks))
