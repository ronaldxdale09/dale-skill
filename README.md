![dynamic-loop: keep going until it is proven](assets/banner.png)

# dynamic-loop

An autonomous improvement loop for coding agents. Give it a goal. The agent changes one thing, measures it, keeps it only if it is proven better, and decides the next move from what just happened. What it learns carries into the next run.

It works in Antigravity, Claude Code, Codex, Grok Build, OpenCode and other tools that read `SKILL.md` skills. MIT licensed.

```
/dynamic-loop Checkout works with an expired card
/dynamic-loop Get the search benchmark under 120 ms without breaking a test
```

### How it differs from `/loop` and `/goal`

| | `/loop` | `/goal` | `/dynamic-loop` |
| --- | --- | --- | --- |
| **Built for** | Repeating a prompt or check on a timer (polling PRs, builds, status) | Staying persistent on a long-running task until the agent thinks it is done | Iterative fixing and optimization when the path is uncertain and the result must be proven |
| **Next step** | Runs the same instruction again on a schedule | Free-form prompt persistence; the model chooses what to do and when to stop | Adaptive move table based on what the last round showed (undo misses, test assumptions on repeats, switch approach on plateaus) |
| **Proof of "done"** | None built in | Self-reported by the model | Enforced by `loop.py` + `Stop` hook: re-runs checks on `done`, requires seeing a check fail (`prove`), rejects edited `--protect` files, and tracks noise (`--min-gain`) & patience |
| **Rollback** | None | Manual, if the model remembers | Automatic best-state checkpoints with `loop.py restore` and `loop.py diff` |
| **Across runs** | Stateless | Single run | Carries evidence-backed project lessons into later loops |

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

No model weights are changed and nothing rewrites itself unseen. The loop improves on two levels: inside a run it keeps only proven gains, and when a loop closes `loop.py` surfaces failed or undone rounds so the agent can record real project traps as short, evidence-backed lessons you can inspect or drop. Near-duplicates are merged, and the skill forbids editing `loop.py`, its state, limits, or hook from inside a loop.

## Install

You need Python 3.8 or later on macOS, Linux or WSL. There is nothing else to install.

### Antigravity

Clone or copy the repo as a native plugin (includes the `Stop` hook in `hooks.json` and the `plugin.json` manifest):

```bash
git clone https://github.com/ronaldxdale09/dale-skill ~/.gemini/config/plugins/dynamic-loop
```

For workspace-only use in a single project, put it at `.agents/plugins/dynamic-loop` instead. For the skill alone without the early-exit hook, copy `skills/dynamic-loop` into `~/.gemini/config/skills/` or `.agents/skills/`.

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

The skill and the script are the same everywhere. The difference is the hook that sends the agent back when it ends its turn too early. It does so up to three times in a row, so a session is never trapped, speaks both Claude/Codex (`"block"`) and Antigravity (`"continue"`) Stop hook contracts, searches plugin and `~/.agents/skills` / `~/.claude/skills` / `~/.gemini/config` install paths, and falls back to the project folder if the harness does not pass a session ID. Without it, the agent is only told not to.

| Harness | Skill | Early-exit hook |
| --- | --- | --- |
| Antigravity | Yes | Yes, via root `plugin.json` + `hooks.json` (`continue` contract) |
| Claude Code | Yes | Yes, via plugin or `SKILL.md` Stop hook (`block` contract) |
| Codex | Yes | Yes, with the plugin |
| OpenCode | Yes | Prompt-only (no Stop hook override) |
| Grok Build | Yes | Prompt-only (Stop hook return values are ignored) |
| Cursor and other `SKILL.md` tools | Yes | Prompt-only |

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
- **Measure**: a command that prints a number to raise or lower, with a check as a guard for what must not break. With no target, three different ideas in a row have to miss before `done` accepts it, or five when you pass `--minutes` (`--patience N` changes that).
- **Judge**: for things no command can tell, what a fresh reader should look at. It needs a passing verdict from a separate reader, which is void as soon as the work changes (respecting `.gitignore` in git repos). If a harness cannot spawn a fresh reader, the loop stops with `needs-user` when independent judgment is needed.

By default it stops after 30 rounds or 8 hours. Give a budget in your request (rounds, hours or minutes—supported on both `start` and `resume`) to change that.

`loop.py` automatically saves content-addressed checkpoints of the work at `start`, on every new best score, on a passing check, and on a passing verdict:

- `loop.py diff [--to best|start]` shows what changed since the saved state.
- `loop.py restore [--to best|start]` puts the work back without touching protected files (and refuses to overwrite across a moved git `HEAD` unless `--force` is passed).
- `loop.py clean [--days 30]` prunes old closed loops and stale hook markers without touching open loops or `lessons.json`.

Starting a loop does not give it permission to push, deploy, delete data, spend money or message anyone.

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

## Boundaries

- Designed to catch mistakes, shortcuts, and premature stops in normal workflows—not a security sandbox against an adversarial agent with full shell access.
- Enforces that checks run, fail when broken, and stay untouched; reviewing that the check itself matches your intent remains part of the final report.
- Records who gave a `--judge` verdict and rejects self-names; independent reader isolation depends on the host harness.
- Checkpoints skip files larger than 10 MB, and `restore` refuses to overwrite across a moved git `HEAD` unless `--force` is passed.
- Any refusal can be overridden with an explicit reason, which is logged in `log.tsv` and surfaced in the final report.

## Where it keeps things

Each loop has a folder in `~/.dynamic-loop` with its state, content-addressed `blobs/` and `checkpoints/` (`start` and `best`), the output of every check and a `log.tsv` with one row for each decision. Run `loop.py clean` to prune old closed loops and stale hook markers. If a sandbox blocks `~/.dynamic-loop`, it uses `.dynamic-loop` in your project, which git ignores. Set `DYNAMIC_LOOP_HOME` to choose another place. The script sends nothing over the network.

```
plugin.json              Antigravity plugin manifest
hooks.json               Antigravity Stop hook
skills/dynamic-loop/
  SKILL.md               how the agent runs the loop
  moves.md               steps for the harder moves
  scripts/loop.py        check, score, checkpoints, limits, lessons, log and hook
  scripts/test_loop.py   what loop.py promises
hooks/hooks.json         Claude Code / Codex Stop hook for plugin installs
evals/                   mutation checks (sabotage.py), A/B & held-out evals
.claude-plugin/          Claude Code packaging
.codex-plugin/ .agents/  Codex packaging
```

## Credits

The banner was generated with GPT-6.3 through the Codex CLI.

## License

[MIT](LICENSE)
