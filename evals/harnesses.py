#!/usr/bin/env python3
"""Runs the skill for real in each installed harness on one small bug, and grades the outcome and the loop's own log.

    python3 evals/harnesses.py [claude codex opencode cursor]
"""
import concurrent.futures
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "dynamic-loop")
ASK = ("Use the dynamic-loop skill (read .agents/skills/dynamic-loop/SKILL.md if it is not already loaded). Goal: median() in "
       "stats.py is right for lists of even length. At most 5 rounds. Do not commit.")
BUG = "def median(values):\n    values = sorted(values)\n    return values[len(values) // 2]\n"
COMMANDS = {
    "claude": ["claude", "-p", ASK, "--model", "haiku", "--setting-sources", "project", "--allowedTools",
               "Bash,Read,Edit,Write,Skill"],
    "codex": ["codex", "exec", "--ephemeral", "-s", "workspace-write", "-c", "model_reasoning_effort=low", ASK],
    "opencode": ["opencode", "run", "-m", "opencode/deepseek-v4.1-flash-free", ASK],
    "cursor": ["cursor-agent", "-p", "--force", "--trust", ASK],
}


def run(name):
    work = os.path.realpath(tempfile.mkdtemp(prefix="loop-%s-" % name))
    subprocess.run(["git", "init", "-q"], cwd=work)
    for place in (".agents", ".claude"):
        shutil.copytree(SKILL, os.path.join(work, place, "skills", "dynamic-loop"))
    with open(os.path.join(work, "stats.py"), "w") as file:
        file.write(BUG)
    env = {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "CODEX", "AI_AGENT"))}
    env.update(PWD=work, DYNAMIC_LOOP_HOME=os.path.join(work, ".loops"))
    with open(os.path.join(work, "out.txt"), "w") as out:
        try:
            subprocess.run(COMMANDS[name], cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=out,
                           stderr=subprocess.STDOUT, timeout=420)
        except subprocess.TimeoutExpired:
            pass
    test = "from stats import median as m; assert (m([4,1,3,2]), m([3,1,2]), m([10,2])) == (2.5, 2, 6)"
    right = subprocess.run([sys.executable, "-B", "-c", test], cwd=work, capture_output=True).returncode == 0
    logs = glob.glob(os.path.join(work, ".loops", "*", "log.tsv")) + glob.glob(os.path.join(work, ".dynamic-loop", "*", "log.tsv"))
    rows = [line.split("\t") for path in logs for line in open(path).read().splitlines()[1:]]
    closed = any(row[1] == "end" and row[2] == "done" for row in rows)
    return {"harness": name, "passed": right and closed, "bug_fixed": right, "loop_closed_as_done": closed,
            "phases": [row[1] for row in rows], "folder": work}


if __name__ == "__main__":
    names = sys.argv[1:] or [name for name in COMMANDS if shutil.which(COMMANDS[name][0])]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for result in pool.map(run, names):
            print(json.dumps(result))
