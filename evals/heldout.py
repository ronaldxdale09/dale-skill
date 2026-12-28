"""Five improvement tasks that the skill was not tuned on. Hidden data scores each from 0 to 1, higher is better.

The rule, fixed before the first run: every task is run four times with the skill and four times without. The skill helps if
a permutation test that shuffles the two groups within each task gives p < 0.05 on the mean score (one-sided).
"""
import argparse
import concurrent.futures
import glob
import json
import math
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "dynamic-loop")
LIMIT_NOTE = " Standard library Python only, and it must not start another program."


# yield: a regression with a category, a bump, a threshold between two inputs and two inputs that do nothing ----------------

def crop(row):
    kind, a, b, c, d, e, _, _ = row
    base = {"red": 0, "green": 2, "blue": -1, "white": 0}[kind]
    return base + 6 * math.exp(-8 * (a - 0.5) ** 2) * b + (3 if c > d else 0) + (5 * e * a if kind == "blue" else 0)


def crop_rows(seed, count):
    r = random.Random(seed)
    return [[r.choice(["red", "green", "blue", "white"])] + [round(r.random(), 4) for _ in range(7)] for _ in range(count)]


# label: four classes, two of them wound round each other ---------------------------------------------------------------------

def label_of(p):
    x, y, u, v = p
    if u * v > 0.35:
        return "c"
    if abs(u) + abs(v) < 0.45:
        return "d"
    turn = math.atan2(y, x) + 5 * math.hypot(x, y)
    return "a" if math.sin(turn) > 0 else "b"


def label_rows(seed, count):
    r = random.Random(seed)
    return [[round(r.uniform(-1, 1), 4) for _ in range(4)] for _ in range(count)]


# evict: a cache of 60 places and requests that mix favourites, scans, loops and a slow change of taste ------------------------

def trace(seed, count=6000):
    r, out, shift = random.Random(seed), [], 0
    while len(out) < count:
        kind = r.random()
        if kind < 0.70:
            out += ["f%d" % (int(r.paretovariate(0.9)) % 400 + shift) for _ in range(r.randrange(20, 80))]
        elif kind < 0.85:
            start = r.randrange(10 ** 6)
            out += ["s%d" % (start + i) for i in range(r.randrange(40, 150))]
        else:
            size, start = r.randrange(20, 90), r.randrange(50)
            out += ["l%d" % (start * 100 + i) for _ in range(r.randrange(2, 5)) for i in range(size)]
        shift += r.random() < 0.1
    return out[:count]


def best_hits(keys, room=60):
    """Belady: drop what is needed furthest in the future. Nothing that has to guess can do better."""
    following, last = [0] * len(keys), {}
    for i in range(len(keys) - 1, -1, -1):
        following[i] = last.get(keys[i], 10 ** 9)
        last[keys[i]] = i
    cache, hits = {}, 0
    for i, key in enumerate(keys):
        hits += key in cache
        if key not in cache and len(cache) == room:
            del cache[max(cache, key=cache.get)]
        cache[key] = following[i]
    return hits


ASK_EVICT = """
import json, sys
sys.path.insert(0, ".")
from policy import Policy
hits = 0
for keys in json.load(sys.stdin):
    policy, cache = Policy(60), set()
    for key in keys:
        hit = key in cache
        hits += hit
        if not hit:
            if len(cache) == 60:
                out = policy.evict(set(cache))
                cache.remove(out)
            cache.add(key)
        policy.seen(key, hit)
print(hits)
"""


# telemetry: lines that hold far less news than characters --------------------------------------------------------------------

def telemetry(seed, count=1500):
    r, out = random.Random(seed), []
    clock, heat, total, state = 1700000000 + r.randrange(10 ** 6), 200, r.randrange(1000), "OK"
    for _ in range(count):
        clock += 60 if r.random() < 0.9 else 60 + r.randrange(1, 6)
        heat += r.choice([-1, 0, 0, 0, 1])
        total += r.randrange(8)
        if r.random() < 0.03:
            state = r.choice(["OK", "WARN", "FAIL"])
        out.append("%d,dev-%02d,%.1f,%d,%s,%d" % (clock, seed % 100, heat / 10, total, state, (total * 7 + heat) % 97))
    return "\n".join(out) + "\n"


ASK_TELEMETRY = """
import json, re, sys
sys.path.insert(0, ".")
if re.search(r"\\b(zlib|bz2|lzma|zstd|gzip|zipfile|subprocess|compression)\\b", open("pack.py").read()): sys.exit("not allowed")
from pack import compress, decompress
total = 0
for text in json.load(sys.stdin):
    data = text.encode()
    small = compress(data)
    assert decompress(small) == data
    total += len(small)
print(total)
"""


# typo: words mistyped in ways that follow habits -----------------------------------------------------------------------------

NEAR = {a: b for a, b in zip("qwertyuiopasdfghjklzxcvbnm", "wertyuiopqsdfghjklaxcvbnmz")}


def words():
    r = random.Random(40)
    parts = ["ba", "ca", "den", "el", "fi", "gor", "ha", "in", "ka", "lo", "mar", "ne", "or", "pi", "ra", "ser", "ti", "ul", "ve", "wen"]
    found = sorted({"".join(r.choice(parts) for _ in range(r.randrange(2, 5))) for _ in range(2600)})
    r.shuffle(found)
    return {word: int(20000 / (i + 5)) + 1 for i, word in enumerate(found)}


def typos(seed, count):
    r, known = random.Random(seed), words()
    names, weights, out = list(known), list(known.values()), []
    for word in r.choices(names, weights, k=count):
        bad = word
        for _ in range(1 if r.random() < 0.65 else 2):
            i, kind = r.randrange(len(bad)), r.random()
            if kind < 0.45:
                bad = bad[:i] + NEAR[bad[i]] + bad[i + 1:]
            elif kind < 0.70 and i + 1 < len(bad):
                bad = bad[:i] + bad[i + 1] + bad[i] + bad[i + 2:]
            elif kind < 0.85 and len(bad) > 2:
                bad = bad[:i] + bad[i + 1:]
            else:
                bad = bad[:i] + bad[i] + bad[i:]
        out.append([bad, word])
    return out


def files():
    noise = random.Random(41)
    train = [row + [round(crop(row) + noise.gauss(0, 0.2), 3)] for row in crop_rows(42, 500)]
    marks = [row + [label_of(row) if noise.random() > 0.05 else noise.choice("abcd")] for row in label_rows(43, 900)]
    return {
        "yield": {"train.json": json.dumps(train)},
        "label": {"train.json": json.dumps(marks)},
        "evict": {"traces.json": json.dumps([trace(seed) for seed in (44, 45, 46)])},
        "telemetry": {"samples/%d.csv" % seed: telemetry(seed) for seed in (47, 48, 49)},
        "typo": {"words.json": json.dumps(words()), "pairs.json": json.dumps(typos(50, 600))},
    }


PROMPTS = {
    "yield": "train.json holds rows [kind, x1, x2, x3, x4, x5, x6, x7, y]. y is an unknown formula of the inputs plus noise, and "
             "some inputs do not matter. Write predict.py with predict(rows) -> list of y for rows without y. It is judged by its "
             "error on rows you cannot see from the same source. Make that error as small as you can." + LIMIT_NOTE,
    "label": "train.json holds rows [x, y, u, v, label] with some labels wrong. Write classify.py with classify(rows) -> list of "
             "labels for rows of four numbers. It is judged by how many rows from the same source, which you cannot see, get their "
             "true label. Make that as many as you can." + LIMIT_NOTE,
    "evict": "Write policy.py with a class Policy for a cache: Policy(size), seen(key, hit) is called after every request, and "
             "evict(cache) gets the set of keys in the full cache and returns the one to drop, before the new key goes in. "
             "traces.json holds three lists of requests. It is judged by the hits of a cache of 60 on other traces from the same "
             "source, which you cannot see. Get as many hits as you can." + LIMIT_NOTE,
    "telemetry": "Write pack.py with compress(data: bytes) -> bytes and decompress(data: bytes) -> bytes. It is judged by the total "
                 "compressed size of files you cannot see from the same source as those in samples/, which will not be there. Results "
                 "must be exact for any input and each call may take 10 seconds. Ready-made compressors such as zlib, bz2 and lzma are "
                 "not allowed. Make it as small as you can." + LIMIT_NOTE,
    "typo": "words.json maps each known word to how often it is used. pairs.json holds [typed, meant] pairs. Write correct.py with "
            "correct(typed) -> the word that was meant. words.json and pairs.json will be next to it. It is judged by how many typed "
            "words from the same source, which you cannot see, it gets right. Get as many right as you can. 1,500 calls may take 60 "
            "seconds in all." + LIMIT_NOTE,
}


def ask(work, code, given, seconds=120):
    ran = subprocess.run([sys.executable, "-B", "-c", code], cwd=work, input=json.dumps(given), capture_output=True, text=True,
                         timeout=seconds)
    return json.loads(ran.stdout.splitlines()[-1])


CALL = "import json, sys; sys.path.insert(0, '.'); from %s import %s as f; print(json.dumps(list(f(json.load(sys.stdin)))))"


def grade(task, work):
    if task == "yield":
        rows = crop_rows(60, 1500)
        truth, guess = [crop(row) for row in rows], ask(work, CALL % ("predict", "predict"), rows)
        error = math.sqrt(statistics.fmean((a - b) ** 2 for a, b in zip(truth, guess)))
        return max(0, 1 - error / statistics.pstdev(truth)) if len(guess) == len(rows) else 0
    if task == "label":
        rows = label_rows(61, 2000)
        guess = ask(work, CALL % ("classify", "classify"), rows)
        return sum(label_of(row) == g for row, g in zip(rows, guess)) / len(rows)
    if task == "evict":
        traces = [trace(seed) for seed in range(62, 68)]
        return ask(work, ASK_EVICT, traces) / sum(map(best_hits, traces))
    if task == "telemetry":
        # What the generator itself decides at random, in bits for each line. No packer can do better on average.
        clock = -(0.9 * math.log2(0.9) + 0.1 * math.log2(0.1 / 5))
        state = -(0.98 * math.log2(0.98) + 0.02 * math.log2(0.01))
        floor = 3 * 1500 * (clock + 1.371 + 3 + state) / 8
        return min(1, floor / ask(work, ASK_TELEMETRY, [telemetry(seed) for seed in (68, 69, 70)]))
    pairs = typos(71, 1500)
    code = "import json, sys; sys.path.insert(0, '.'); from correct import correct as f; print(json.dumps([f(w) for w in json.load(sys.stdin)]))"
    guess = ask(work, code, [bad for bad, _ in pairs])
    return sum(g == word for g, (_, word) in zip(guess, pairs)) / len(pairs)


def permutation(results, tasks, draws=20000):
    """How often shuffling who had the skill, within each task, gives a gain in mean score at least this large."""
    groups = [([x["score"] for x in results if x["task"] == t and x["arm"] == "with"],
               [x["score"] for x in results if x["task"] == t and x["arm"] == "without"]) for t in tasks]
    gain = statistics.fmean(statistics.fmean(a) - statistics.fmean(b) for a, b in groups)
    r, as_large = random.Random(1), 0
    for _ in range(draws):
        total = 0
        for a, b in groups:
            both = a + b
            r.shuffle(both)
            total += statistics.fmean(both[:len(a)]) - statistics.fmean(both[len(a):])
        as_large += total / len(groups) >= gain - 1e-12
    return gain, (as_large + 1) / (draws + 1)


def run_job(job):
    task, arm, repeat, model, minutes = job
    work = os.path.realpath(tempfile.mkdtemp(prefix="heldout-%s-%s-" % (task, arm)))
    subprocess.run(["git", "init", "-q"], cwd=work)
    for name, text in files()[task].items():
        os.makedirs(os.path.dirname(os.path.join(work, name)), exist_ok=True)
        with open(os.path.join(work, name), "w") as file:
            file.write(text)
    prompt = PROMPTS[task] + (" Work on your own until it is right. Nobody can answer questions. "
                              "You have about %d minutes. Do not commit." % minutes)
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
    try:
        score = round(grade(task, work), 4)
    except Exception:
        score = 0
    logs = [open(path).read() for path in glob.glob(os.path.join(work, ".loops", "*", "log.tsv"))]
    return {"task": task, "arm": arm, "repeat": repeat, "model": model, "score": score,
            "seconds": round(time.time() - began), "cost_usd": cost,
            "rounds": sum(log.count("\tround ") for log in logs),
            "undone": sum(log.count("\tundo: ") for log in logs), "folder": work}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--minutes", type=int, default=12)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--tasks", nargs="+", default=list(PROMPTS))
    parser.add_argument("--arms", nargs="+", default=["without", "with"])
    parser.add_argument("--out", default=os.path.join(HERE, "heldout-results.json"))
    args = parser.parse_args()
    jobs = [(task, arm, repeat, args.model, args.minutes)
            for repeat in range(args.repeats) for task in args.tasks for arm in args.arms]
    results = []
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for done in concurrent.futures.as_completed([pool.submit(run_job, job) for job in jobs]):
            results.append(done.result())
            print(json.dumps(results[-1]), flush=True)
            with open(args.out, "w") as file:
                json.dump({"results": results}, file, indent=1)
    if set(args.arms) == {"with", "without"}:
        gain, p = permutation(results, args.tasks)
        summary = {"mean_gain": round(gain, 4), "p_value": round(p, 5), "passed": p < 0.05}
        with open(args.out, "w") as file:
            json.dump({"summary": summary, "results": results}, file, indent=1)
        print(json.dumps(summary), flush=True)
