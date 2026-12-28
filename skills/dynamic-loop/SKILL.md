---
name: dynamic-loop
description: "Autonomous improvement loop. Work toward a goal in rounds when the path is not known in advance: change one thing, measure it, keep only what is proven better, and carry what was learned into later loops. A script runs the check, snapshots the best state and keeps the best score, so \"done\" is proven and not claimed. Use when the user types /dynamic-loop, says \"dynamic loop\", or asks to keep trying, fixing, optimizing or improving when the path is uncertain or takes multiple rounds. Not for trivial one-edit fixes or running something on a timer."
argument-hint: "<what should be true, or what should improve> | resume | status | stop"
hooks:
  Stop:
    - hooks:
        - type: command
          command: 'for d in "${CLAUDE_SKILL_DIR:-/none}" "${CLAUDE_PLUGIN_ROOT:-/none}/skills/dynamic-loop" "${CODEX_PLUGIN_ROOT:-/none}/skills/dynamic-loop" "${PLUGIN_ROOT:-/none}/skills/dynamic-loop" "${CLAUDE_PROJECT_DIR:-.}/.agents/skills/dynamic-loop" "${CLAUDE_PROJECT_DIR:-.}/.claude/skills/dynamic-loop" "$HOME/.agents/skills/dynamic-loop" "$HOME/.claude/skills/dynamic-loop" "$HOME/.gemini/config/plugins/dynamic-loop/skills/dynamic-loop" "$HOME/.gemini/config/skills/dynamic-loop"; do f="$d/scripts/loop.py"; if [ -f "$f" ]; then exec python3 "$f" hook --called; fi; done'
          timeout: 20
---

# Dynamic loop

**Open the loop before you start the work, whatever its size:** `loop.py start` first, then rounds, then `done`. A result that `loop.py done` has not accepted is a claim, not a result.

After each round, decide the next move from what just happened: what helps most, which tool fits, and whether to go again, wait or stop. Only a proven gain is kept, and each run can leave lessons for the next.

`moves.md`, next to this file, has the steps for the harder moves.

The request: $ARGUMENTS

(If that shows nothing or a literal dollar sign, it is what the user wrote when calling this skill.)

- `resume`, or no request while this folder has an unfinished loop: run `loop.py resume` and go on from its log.
- No request and no unfinished loop: take the goal from the conversation and say what you took.
- `status`: run `loop.py status` and report it. Do not start work.
- `stop`: run `loop.py stop --reason asked --note "..."` and report where it stands.
- Anything else is the goal.

`loop.py` means `python3 "<this skill's folder>/scripts/loop.py"`. The folder is the one this file is in: `${CLAUDE_SKILL_DIR}` where the harness fills that in.

```
loop.py start --goal "..." [--check CMD] [--measure CMD --better higher|lower [--target N] [--min-gain N] [--patience 3]]
              [--judge "what a reader looks at"] [--protect FILE ...] [--work FILE ...]
              [--rounds 30] [--hours 8 | --minutes N] [--check-timeout 900]
loop.py round --did "..." --why "what the last result showed" [--evidence "path or commit"] [--no-check "why"]
loop.py restore [--to best|start] [--force]
loop.py diff [--to best|start]
loop.py prove --broke "what you broke on purpose"
loop.py verdict pass|fail --by "who" --found "what they said"
loop.py wait --for "..."
loop.py done --evidence "what you looked at and saw"
loop.py stop --reason needs-user|unreachable|not-worth-it|limit|asked --note "..."
loop.py lesson ["..." --evidence "..." [--everywhere]] [--drop ID]
loop.py resume [ID] [--rounds MORE] [--hours MORE | --minutes MORE]
loop.py status [--all]
loop.py clean [--days 30]
```

## Start

1. Say the goal in one sentence as something that will be true. If it is vague, take the strictest sensible reading and say which.
2. Choose how it is judged before you touch anything. Read "Choose the check" in `moves.md` first.

	| The goal is | Use | It can close when |
	| --- | --- | --- |
	| True or false | `--check`, a command that passes only when the goal is met | it passes, and was seen to fail |
	| A number to improve | `--measure`, a command whose last line holds that one number, with `--check` as a guard that passes now and must keep passing | it is at its best score and meets the target. With no target, three different ideas in a row have to miss first, or five when you pass `--minutes` |
	| Something no command can tell | `--judge`, what a fresh reader looks at | a reader who did not do the work passes it as it is now. If your harness cannot spawn a fresh reader, stop with `needs-user` when independent judgment is needed |

3. Open the loop. `--protect` what defines success, such as tests and benchmarks (even if your test runner takes no path argument). `--work` is what you are there to change. Every file the command names has to be one or the other, also a test you have yet to write.

	```
	# Check: bug fix or behaviour
	loop.py start --goal "Expired cards return a clear decline" --check "pytest -q tests/checkout" --protect tests/checkout --work src/checkout.py

	# Measure: speed, size, accuracy or score
	loop.py start --goal "Search answers faster" --measure "python3 bench/search.py" --better lower --target 120 --min-gain 5 --check "pytest -q tests/search" --protect bench tests/search --work src/search.py

	# Judge: clarity, design or copy
	loop.py start --goal "Onboarding guide is clear to a first-time user" --judge "Can a new reader set up and run the app without guessing?" --work docs/onboarding.md
	```

4. Exploring, solving and trying ideas are rounds too. Do them inside the loop.
5. Read the starting result and any lessons it prints. Drop a lesson that this run shows to be wrong.

The limits are 30 rounds and 8 hours. When the user gives a time, pass it as `--minutes`, less a tenth to finish in, and set `--target` only when the user gave a number. You cannot feel time pass: the clock `loop.py` prints is the only one to go by, and there is usually far more left than you think.

## Each round

1. **Look.** Read the last result in full, and check what else moved: commits, a message, a helper that finished.
2. **Decide.** Find the row that matches. Say it in one line.
3. **Do one thing**, small enough that its result has one explanation.
4. **Record** it with `loop.py round`. It runs the check and the measure, and says when results repeat. If it may run longer than your command limit, raise the limit or run it in the background and wait. Use `--no-check` only when this round could not change the result.
5. **Keep or undo.** `loop.py` saves the work automatically at `start`, on every new best score, and on a passing check. Keep what moved the check or set a new best score; commit if commits are allowed. Undo losing rounds in full with `loop.py restore` (inspect changes first with `loop.py diff`). A change that might help is not kept.

| The last round showed | Next move | Section in `moves.md` |
| --- | --- | --- |
| It got closer, or a piece now passes a test of its own | Keep it and take the next smallest step | |
| No change, or worse | Undo it. Try a different cause, not a variation | |
| The same failure twice | Write down what both attempts assumed. Test that before another fix | Question the assumption |
| A failure you cannot explain | Stop changing things. Trace it back to the first place it goes wrong | Trace the failure |
| You cannot tell what happened | Fix how you observe it first | See what is happening |
| The score did not beat the best | Undo it. Look at where the score is lost before the next idea | Move a number |
| Two or three ways could work | Try them side by side in separate copies and let the results choose | Compare the ways |
| Several pieces that do not depend on each other | Give each to a helper with its own copy, then review each result | Share the work |
| It is much bigger than it looked | Split it and take the riskiest unknown first | Break it down |
| Something outside changed | Re-read it. Drop every plan that rested on the old facts | |
| It depends on something still running | Do other useful work, then wait | Wait |
| The next step cannot be undone, reaches other people, or needs something only the user has | Do everything else first, then stop with `needs-user` | |
| It passed too easily | Suspect the check. Break the work on purpose and run `prove` | Look at the real thing |
| The check passes | `prove` it once, look at the real thing yourself, then `done` | Look at the real thing |
| The goal cannot be met, or what is left costs more than it is worth | Stop and say so, with the evidence | |

**With a measure, get a simple version in early, then keep going until the script lets you finish.** Before each idea, look at where the score is lost: which cases, how much each costs, what a perfect answer would score. Go for the biggest loss first, and change the kind of approach before you tune the numbers in it. Judge on data that was not used to build the answer, or you will measure memory.

Pick again every round. Read a named section the first time its row comes up.

Start with the cheapest tool that could prove you wrong. If one fails twice the same way, change the tool. When stuck, ask a reader who has not seen your reasoning.

## Tests that can fail

A test that passes whatever the code does is worse than none, because the loop will stop on it. For every test you write or rely on:

- See it fail before the fix, for the right reason.
- Once it passes, break the real behaviour on purpose, run `prove`, and put the work back.
- Take expected values from the spec, a worked example or another way to compute them. Never from what the code printed, and never by repeating its formula.
- Test what a user or caller sees, not that a mock was called. Mock only what you cannot run.
- Delete a test that cannot fail or that catches nothing the others miss.

## Ending

Do not end the turn while the loop is open and nothing is running. A hook enforces this in some harnesses only.

- **Met.** Go back to the best state (`loop.py restore` if needed), look at the real thing, then run `done`. It runs everything again and refuses if the goal is not met. When a mistake would be costly, first let a fresh helper try to break the result, without your reasoning.
- **Not met.** Run `stop` with where it stands and what would unblock it. An honest stop is a good result.

Never weaken the check, special-case its inputs, skip a test or redefine the goal so that it passes. If the check itself is wrong, say so and fix it as its own round. `done` has a flag to explain each exception (`--check-changed`, `--never-failed`, `--worse-than-best`, `--best-possible`). Repeat any you use in the report.

When it closes, ask what would have saved rounds. If a later loop here would need it, keep it with `lesson` and its evidence. Most runs teach one or none.

## Rules in every round

The user's words come first, with their instruction files (CLAUDE.md, AGENTS.md, GEMINI.md) and memory. Then this file.

- Settle a question by running something, not by asking. For a value that can be changed later, pick the likeliest, go on, and list it in the report.
- Starting a loop is not permission to push, deploy, delete data, spend money, change a shared setting or message anyone.
- Leave work you did not make as you found it. Before the first change, make sure you can get back.
- Fix the cause where it starts. Prefer deleting to adding. The change should read as if the code had always been written that way.
- Proven, not proven, or unclear. Unclear is not a pass.
- You own what helpers return. Read the change, not their summary. Only you run `loop.py`.
- The loop may improve how it works, not what holds it. From inside a loop, do not edit the `loop.py` that runs it, its state, its limits or its hook. When this skill is the work, run the loop from a copy.
- After the conversation is summarized, run `loop.py status` and read the log before the next round.

Between rounds, write one line: the round, what it showed, what comes next.

## Report

Lead with what is different for the user now, and whether the goal was met. Then the command that judged it, its final result and how you know it can fail, the turns where evidence changed your mind, what is left or only they can do, how many rounds it took, any lesson kept, and the path of the log.
