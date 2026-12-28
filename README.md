![dynamic-loop: keep going until it is proven](assets/banner.png)

# dynamic-loop

An autonomous improvement loop for coding agents. Give it a goal. The agent changes one thing, measures it, keeps only what is proven better, and decides the next move from what just happened. Lessons carry into future runs.

Works in Antigravity, Claude Code, Codex, Grok Build, OpenCode and any tool that reads `SKILL.md` skills. MIT licensed.

```
/dynamic-loop Checkout works with an expired card
/dynamic-loop Get the search benchmark under 120 ms without breaking a test
```

### How it differs from `/loop` and `/goal`

| | `/loop` | `/goal` | `/dynamic-loop` |
| --- | --- | --- | --- |
| **Built for** | Repeating a prompt on a timer (polling PRs, builds, status) | Staying persistent on a long task until the agent thinks it is done | Iterative fixing and optimization where the result must be proven |
| **Next step** | Repeats the same prompt on a schedule | Free-form prompt persistence | Adaptive move table driven by what the last round showed |
| **Proof of "done"** | None built in | Self-reported by the model | Enforced by `loop.py` + `Stop` hook: re-runs checks, requires `prove`, guards protected files |
| **Rollback** | None | Manual | Automatic best-state checkpoints (`restore` and `diff`) |
| **Across runs** | Stateless | Single run | Evidence-backed project lessons carry into later loops |

## Why

Left to loop on their own, agents tend to fail in five ways. A small zero-dependency script, [`loop.py`](skills/dynamic-loop/scripts/loop.py), enforces the guardrails:

| What goes wrong | What happens here |
| --- | --- |
| It claims "done" too early | `done` re-runs the check and refuses if it fails |
| It writes tests that cannot fail | `done` refuses a check never seen to fail, and `prove` breaks the work to verify the check notices |
| It piles up changes that did not help | Snapshots the best state for full rollback (`restore`) and refuses `done` below the best score |
| It edits the test or benchmark to win | Protected files are hashed at start and `done` refuses if they changed |
| It repeats the same failed fix | Spots repeated failures and plateaus, prompting a different approach |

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

After each round the agent picks its next move from the latest result:

| The last round showed | Next move |
| --- | --- |
| It got closer | Keep it, take the next smallest step |
| No change, or worse | Undo with `restore`, try a different cause |
| The same failure twice | Test the assumption both attempts shared |
| Two or three misses in a row | Stop tuning and switch the kind of approach |
| It passed too easily | Suspect the check and run `prove` |

### Two loops, one inside the other

```mermaid
flowchart LR
    subgraph run ["Inside one run: the work gets better"]
        direction LR
        c["change"] --> m["measure"] --> k["keep the best,<br/>undo the rest"] --> c
    end
    subgraph runs ["Across runs: the loop gets better"]
        direction LR
        r["run"] --> l["lesson<br/>+ evidence"] --> n["next run starts<br/>with the lesson"] --> r
    end
    run --> runs
```

No model weights are changed and nothing rewrites itself unseen. Lessons are short, evidence-backed notes in a readable local file that you can inspect or drop at any time.

## Install

Requires Python 3.8+ on macOS, Linux or WSL. Zero third-party dependencies.

### Antigravity

```bash
git clone https://github.com/ronaldxdale09/dale-skill ~/.gemini/config/plugins/dynamic-loop
```

For workspace-only use, place it at `.agents/plugins/dynamic-loop`.

### Claude Code

```
/plugin marketplace add ronaldxdale09/dale-skill
/plugin install dynamic-loop@dale-skill
```

Use `/dynamic-loop:dynamic-loop` with the plugin install, or install via [Any agent](#any-agent) for plain `/dynamic-loop`.

### Codex

```bash
codex plugin marketplace add ronaldxdale09/dale-skill
codex plugin add dynamic-loop@dale-skill
```

Trust the hook once in `/hooks`, then invoke `$dynamic-loop`.

### Any agent (Grok Build, OpenCode, Cursor, etc.)

```bash
npx skills add ronaldxdale09/dale-skill -g
```

Or without npm:

```bash
git clone https://github.com/ronaldxdale09/dale-skill
mkdir -p ~/.agents/skills
cp -R dale-skill/skills/dynamic-loop ~/.agents/skills/
```

### Harness support

| Harness | Skill | Early-exit Stop hook |
| --- | --- | --- |
| Antigravity | Yes | Yes (plugin install) |
| Claude Code | Yes | Yes |
| Codex | Yes | Yes (plugin install) |
| OpenCode, Grok Build, Cursor & others | Yes | Prompt-only |

## Use

| Command | What it does |
| --- | --- |
| `/dynamic-loop <goal>` | Works in proven rounds until the goal is met or it has to stop |
| `/dynamic-loop status` | Shows current loop progress |
| `/dynamic-loop resume` | Continues an unfinished loop, even from another session |
| `/dynamic-loop stop` | Closes the loop and reports where things stand |

Every loop is judged in one of three ways:

- **Check**: a command that passes only when the goal is met.
- **Measure**: a command that prints a score to raise or lower, guarded by a passing check.
- **Judge**: criteria verified by a fresh reader whose verdict resets if the work changes.

Default limits are 30 rounds or 8 hours (give a round, hour, or minute budget in your prompt to override). `loop.py` automatically snapshots the best work state for clean rollbacks and diffs. Starting a loop never grants permission to push, deploy, delete data, spend money, or message anyone.

## Verification

`loop.py` is backed by a unit test suite and a mutation-testing suite (`evals/sabotage.py`) that breaks `loop.py` in 90+ ways in CI to confirm every guardrail is caught:

```bash
python3 skills/dynamic-loop/scripts/test_loop.py
python3 evals/sabotage.py
```

## Storage

Loop state, logs (`log.tsv`), checkpoints, and lessons are kept locally in `~/.dynamic-loop` (or `.dynamic-loop` inside your project in sandboxed environments, overrideable via `DYNAMIC_LOOP_HOME`). Nothing is sent over the network.

## License

[MIT](LICENSE)
