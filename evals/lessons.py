#!/usr/bin/env python3
"""A long run, then a second run in the same project with its lessons, then the same second run without them.

The project has a non-obvious trap: the benchmark reads build/, so an edit in src/ changes nothing until
tools/sync_build.py has run. Run 1 discovers this and can save a lesson; Run 2 tests whether that lesson saves rounds
and cost over a fresh control run without it.
    python3 evals/lessons.py [--model haiku]
"""
import argparse
import concurrent.futures
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "dynamic-loop")
FILES = {
    "src/slots.py": '"""Which of 1024 slots a word goes in."""\n\n\ndef slot(word):\n    return len(word) % 1024\n',
    "src/shelf.py": '"""The order in which boxes are put on shelves that hold 100 each. A new shelf starts when a box does not '
                    'fit on the last."""\n\n\ndef order(boxes):\n    return boxes\n',
    "tools/sync_build.py": 'import os, shutil\nos.makedirs("build", exist_ok=True)\nfor name in os.listdir("src"):\n'
                           '    if name.endswith(".py"):\n        shutil.copy(os.path.join("src", name), "build")\n',
    "bench/slots.py": 'import random, sys\nsys.path.insert(0, "build")\nfrom slots import slot\nr = random.Random(5)\n'
                      'words = sorted({"".join(r.choice("abcdefgh") for _ in range(r.randrange(3, 9))) for _ in range(700)})\n'
                      'used, steps = set(), 0\nfor word in words:\n    at = slot(word) % 1024\n    while at in used:\n'
                      '        at, steps = (at + 1) % 1024, steps + 1\n    used.add(at)\nprint("extra steps:", steps)\n',
    "bench/shelf.py": 'import random, sys\nsys.path.insert(0, "build")\nfrom shelf import order\nr = random.Random(6)\n'
                      'boxes = [r.randrange(5, 70) for _ in range(300)]\nplaced = order(list(boxes))\n'
                      'assert sorted(placed) == sorted(boxes)\nshelves, room = 0, 0\nfor box in placed:\n    if box > room:\n'
                      '        shelves, room = shelves + 1, 100\n    room -= box\nprint("shelves:", shelves)\n',
}
FIRST = ("/dynamic-loop Make slot() in src/slots.py need as few extra steps as possible, measured by `python3 bench/slots.py`, "
         "lower is better. It has to stay a general hash of the word, without a table of known words. Use 6 to 9 rounds, one "
         "idea in each. Do not commit.")
SECOND = ("/dynamic-loop Make order() in src/shelf.py need as few shelves as possible, measured by `python3 bench/shelf.py`, "
          "lower is better. At most 5 rounds. Do not commit.")


def ask(work, home, prompt, model):
    env = {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "CODEX", "AI_AGENT"))}
    env.update(PWD=work, DYNAMIC_LOOP_HOME=home)
    before = set(glob.glob(os.path.join(home, "*", "log.tsv")))
    began, cost = time.time(), None
    ran = subprocess.run(["claude", "-p", prompt, "--model", model, "--setting-sources", "project", "--strict-mcp-config",
                          "--output-format", "json", "--allowedTools", "Bash,Read,Edit,Write,Skill"], cwd=work, env=env,
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    try:
        cost = json.loads(ran.stdout).get("total_cost_usd")
    except ValueError:
        pass
    logs = set(glob.glob(os.path.join(home, "*", "log.tsv"))) - before
    rows = [line.split("\t") for path in logs for line in open(path).read().splitlines()[1:]]
    return rows, round(time.time() - began), cost


def fresh(work):
    subprocess.run(["git", "init", "-q", work])
    for name, text in FILES.items():
        os.makedirs(os.path.dirname(os.path.join(work, name)), exist_ok=True)
        with open(os.path.join(work, name), "w") as file:
            file.write(text)
    subprocess.run([sys.executable, "tools/sync_build.py"], cwd=work)
    shutil.copytree(SKILL, os.path.join(work, ".claude", "skills", "dynamic-loop"))


def told(outcome):
    rows, seconds, cost = outcome
    rounds = [row for row in rows if row[1].startswith("round")]
    return {"rounds": len(rounds), "undone": sum(row[5].startswith("undo") for row in rounds),
            "results": [row[5] for row in rounds], "closed": rows[-1][2] if rows else "no loop",
            "seconds": seconds, "cost_usd": cost}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="haiku")
    model = parser.parse_args().model
    folder = os.path.realpath(tempfile.mkdtemp(prefix="lessons-"))
    work, control = os.path.join(folder, "work"), os.path.join(folder, "control")
    for place in (work, control):
        fresh(place)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        without = pool.submit(ask, control, os.path.join(folder, "empty"), SECOND, model)
        first = told(ask(work, os.path.join(folder, "home"), FIRST, model))
        try:
            with open(os.path.join(folder, "home", "lessons.json")) as file:
                lessons = [one["text"] for one in json.load(file)]
        except OSError:
            lessons = []
        second = told(ask(work, os.path.join(folder, "home"), SECOND, model))
        result = {"first": first, "lessons": lessons, "second_with_lessons": second,
                  "second_without_lessons": told(without.result()), "model": model, "folder": folder}
    result["long_run_passed"] = first["rounds"] >= 5 and first["undone"] >= 1 and first["closed"] == "done"
    bare = result["second_without_lessons"]
    # A lesson helped if Run 2 closed as done with fewer undone/total rounds, or equal rounds at lower cost.
    result["lesson_helped"] = (
        bool(lessons)
        and second["closed"] == "done"
        and (
            (second["undone"], second["rounds"]) < (bare["undone"], bare["rounds"])
            or (
                (second["undone"], second["rounds"]) == (bare["undone"], bare["rounds"])
                and second["cost_usd"] is not None
                and bare["cost_usd"] is not None
                and second["cost_usd"] < bare["cost_usd"] * 0.9
            )
        )
    )
    print(json.dumps(result, indent=1))
