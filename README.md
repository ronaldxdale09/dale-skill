![dynamic-loop: keep going until it is proven](assets/banner.png)

# dynamic-loop

An autonomous improvement loop for coding agents. Give it a goal. The agent changes one thing, measures it, keeps it only if it is proven better, and decides the next move from what just happened. What it learns carries into the next run.

It works in Claude Code, Codex, Grok Build, OpenCode and other tools that read `SKILL.md` skills. MIT licensed.

```
/dynamic-loop Checkout works with an expired card
/dynamic-loop Get the search benchmark under 120 ms without breaking a test
```

## Why

Left to loop on their own, agents tend to fail in five ways. A small script, [`loop.py`](skills/dynamic-loop/scripts/loop.py), checks what it can and keeps a record of the rest.

| What goes wrong | What happens here |
| --- | --- |
| It says "done" when it is not | `done` runs the check again and refuses if it fails |
| It writes tests that cannot fail | `done` refuses a check that was never seen to fail, and `prove` tests the check by breaking the work |
| It piles up changes that did not help | The script keeps the best score, snapshots the best state so `restore` can undo a losing round in full, and refuses `done` below the best |
| It edits the benchmark or the test to win | Files that define success are declared at the start, and `done` refuses if they changed |
| It tries the same fix again and again | Repeated results and plateaus are spotted, and the agent is told to change its approach |

## How it works

```mermaid
flowchart LR
    G(["Your goal<br/>+ past lessons"]) --> A["<b>Look</b><br/>at the last result"]
    A --> B["<b>Decide</b><br/>and do one thing"]
    B --> D{"Better?"}
    D -- "no: undo" --> A
    D -- "yes: keep" --> E{"Goal met?"}
    E -- "not yet" --> A
    E -- "yes" --> P{"Does the check<br/>notice a break?"}
    P -- "no: fix the check" --> A
    P -- "yes" --> F(["Done, with evidence<br/>+ new lessons"])
```

When it is blocked, out of budget or no longer worth it, the loop closes with an honest stop that says where things stand.

The path is not fixed. After each round the agent picks from a table of moves. A few of them:

| The last round showed | Next move |
| --- | --- |
| It got closer | Keep it, take the next smallest step |
| No change, or worse | Undo it with `restore`, try a different cause |
| The same failure twice | Test the assumption both attempts shared |
| Two or three misses in a row | Stop tuning constants and switch the kind of approach |
| It passed too easily | Suspect the check |

### What "self-improving" means here

Two loops, one inside the other:

```mermaid
flowchart LR
    subgraph run ["Inside one run: the work gets better"]
        direction LR
        c["change"] --> m["measure"] --> k["keep the best,<br/>undo the rest"] --> c
    end
    subgraph runs ["Across runs: the loop gets better"]
        direction LR
        r["run"] --> l["lesson<br/>+ evidence"] --> n["next run<br/>starts ahead"] --> r
    end
    run --> runs
```

This borrows the shape of recursive self-improvement, not the full thing. No model is trained, and nothing rewrites itself unseen. When a loop closes, `loop.py` surfaces the rounds that failed or were undone so the agent can capture real project traps as short lessons in a file you can read. Each lesson needs evidence, near-duplicates are merged, stale ones can be dropped, and the skill tells the agent not to edit the loop's own script, limits or hook, or raise a limit you set.

## Install

You need Python 3.8 or later on macOS, Linux or WSL. There is nothing else to install.

### Claude Code

```
/plugin marketplace add ronaldxdale09/dale-skill
/plugin install dynamic-loop@dale-skill
```

Installed this way, the command is `/dynamic-loop:dynamic-loop`. For plain `/dynamic-loop`, use the [any agent](#any-agent) install instead. Pick one of the two, not both.

### Codex

```bash
codex plugin marketplace add ronaldxdale09/dale-skill
codex plugin add dynamic-loop@dale-skill
```

Open `/hooks` once and trust the hook, which sends Codex back to work when it ends a turn with the loop still open. Then mention `$dynamic-loop` with your goal, or just ask for a dynamic loop.

### Grok Build

Grok Build reads skills from `~/.agents/skills`, which is where the next command puts it. Then type `/dynamic-loop`.

### Any agent

```bash
npx skills add ronaldxdale09/dale-skill -g
```

Or without npm:

```bash
git clone https://github.com/ronaldxdale09/dale-skill
mkdir -p ~/.agents/skills
cp -R dale-skill/skills/dynamic-loop ~/.agents/skills/
```

If your tool looks somewhere else, copy the same folder there. For Claude Code that is `~/.claude/skills/`.

### What works where

The skill and the script are the same everywhere. The difference is the hook that sends the agent back when it ends its turn too early. It does so up to three times in a row, so a session is never trapped, searches plugin and `~/.agents/skills` / `~/.claude/skills` install paths, and falls back to the project folder if the harness does not pass a session ID. Without it, the agent is only told not to.

| Harness | Skill | Early-exit hook | How it was checked |
| --- | --- | --- | --- |
| Claude Code | Yes | Yes | Run for real |
| Codex | Yes | Yes, with the plugin | Run for real, inside its sandbox |
| Grok Build | Yes | No, its terminal app ignores what a Stop hook returns | From its docs, not run |
| OpenCode | Yes | No | Run for real |
| Cursor and others that read `~/.agents/skills` | Yes | No | From their docs, not run |

## Use

Say what should be true, or what should improve—best suited for multi-round optimization, hard bugs, or work where the path is uncertain (not trivial one-edit fixes). The agent chooses the check, opens the loop and reports when it closes.

| You type | It does |
| --- | --- |
| `/dynamic-loop <goal>` | Works until the goal is proven or it has to stop |
| `/dynamic-loop status` | Shows where the loop stands |
| `/dynamic-loop resume` | Goes on with an unfinished loop, even from another session |
| `/dynamic-loop stop` | Closes it and says where it stands |

A loop is judged in one of three ways:

- **Check**: a command that passes only when the goal is met.
- **Measure**: a command that prints a number to raise or lower, with a check as a guard for what must not break. With no target, three different ideas in a row have to miss before `done` accepts it (`--patience N` changes that; pass `--patience 5` for open-ended "as good as you can" goals).
- **Judge**: for things no command can tell, what a fresh reader should look at. It needs a passing verdict from a separate reader, which is void as soon as the work changes (respecting `.gitignore` in git repos). If a harness cannot spawn a fresh reader, the loop stops with `needs-user` when independent judgment is needed.

By default it stops after 30 rounds or 8 hours. Give a budget in your request (rounds, hours or minutes—supported on both `start` and `resume`) to change that.

`loop.py` automatically saves content-addressed checkpoints of the work at `start`, on every new best score, on a passing check, and on a passing verdict:

- `loop.py diff [--to best|start]` shows what changed since the saved state.
- `loop.py restore [--to best|start]` puts the work back without touching protected files (and refuses to overwrite across a moved git `HEAD` unless `--force` is passed).
- `loop.py clean [--days 30]` prunes old closed loops and stale hook markers without touching open loops or `lessons.json`.

Starting a loop does not give it permission to push, deploy, delete data, spend money or message anyone.

### A real run

From a test with Codex on a small `unique()` function, with a benchmark that counts comparisons:

```
start     score 40000
round 1   use a set for hashable values              new best 200
prove     broke: reversed first-seen order           noticed
done      measured again, 32,768 sequences compared  score 200
```

## Does it help?

Not shown yet. The same small model (Claude Haiku) did the same tasks with the skill and without it, and hidden cases decided:

| | Without | With |
| --- | --- | --- |
| Set 1: six well-defined tasks, twice each | 10 of 12 passed | 10 of 12 passed |
| Set 2: five open-ended tasks, three times each | 8 of 15 passed | 7 of 15 passed |
| Average cost of a run in set 2 | $0.008 | $0.013 |

- With so few runs, one task more or less is noise. What the numbers do show is no clear gain, at about 60% more cost.
- The agents mostly solved each task in one round, so there was little looping to benefit from. On `fit`, where more rounds should have helped, they stopped too early with the skill as well.
- Set 1 was mostly too easy, and its `shop` task was worded ambiguously. It ran on an earlier version of the skill, which agents often called without opening a loop. A hook now asks for one. A first start of set 2 was stopped for that fix and run again from the beginning in both groups.
- In a separate run that was asked for 6 to 9 rounds, the agent did seven and undid four. It turned down a benchmark gain that did not hold on other data, and `prove` exposed a weak guard, which it then fixed. Its saved lesson did not help the next run.

So use it when you want a checked result, a record of what was tried and a guard against false "done" claims. Do not expect better answers on tasks an agent already solves in one go.

To test whether the newer checkpointing, `--patience`, and lesson changes beat a bare agent, [`evals/heldout.py`](evals/heldout.py) adds five unseen optimization tasks with a pre-registered permutation test (`p < 0.05`), and [`evals/lessons.py`](evals/lessons.py) tests cross-run lesson transfer on a hidden build-sync trap. All eval scripts and raw results are in [`evals/`](evals).

## Checks that mean something

A test that cannot fail is worse than no test in a loop, because the loop will stop on it. The skill has the agent follow these rules:

- See a test fail before trusting its pass.
- Break the real behaviour once and confirm that the check notices.
- Take expected values from the spec or a worked example, never from the code's own output.
- Test what a user or caller would see, not that a mock was called.
- Delete a test that cannot fail.

This repo is held to the same rules. To test the tests, `loop.py` is broken on purpose in more than 80 ways, and every break has to be caught (run in CI as well).

```bash
python3 skills/dynamic-loop/scripts/test_loop.py
python3 evals/sabotage.py
```

## What it cannot do

- It stops mistakes and shortcuts, not an agent set on cheating. An agent that can run commands could edit the loop's own files.
- It cannot know whether a check is the right one for your goal. Read the check in the report.
- It records who gave a verdict and rejects obvious self-names, but cannot prove that a separate reader gave it.
- Checkpoints skip files larger than 10 MB and `restore` refuses to clobber a moved git `HEAD` without `--force`.
- Refusals can be overridden with a reason, which goes in the log and the report.

## Where it keeps things

Each loop has a folder in `~/.dynamic-loop` with its state, content-addressed `blobs/` and `checkpoints/` (`start` and `best`), the output of every check and a `log.tsv` with one row for each decision. Run `loop.py clean` to prune old closed loops and stale hook markers. If a sandbox blocks `~/.dynamic-loop`, it uses `.dynamic-loop` in your project, which git ignores. Set `DYNAMIC_LOOP_HOME` to choose another place. The script sends nothing over the network.

```
skills/dynamic-loop/
  SKILL.md               how the agent runs the loop
  moves.md               steps for the harder moves
  scripts/loop.py        check, score, checkpoints, limits, lessons, log and hook
  scripts/test_loop.py   what loop.py promises (72 tests)
hooks/hooks.json         the early-exit hook for plugin installs
evals/                   mutation checks (sabotage.py), A/B & held-out evals
.claude-plugin/          Claude Code packaging
.codex-plugin/ .agents/  Codex packaging
```

## Credits

The banner was generated with GPT-6.3 through the Codex CLI.

## License

[MIT](LICENSE)
