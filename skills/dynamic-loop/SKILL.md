---
name: dynamic-loop
description: "Autonomous improvement loop. Work toward a goal in rounds when the path is not known in advance: change one thing, measure it, keep only what is proven better, and carry what was learned into later loops. A script runs the check and keeps the best score, so \"done\" is proven and not claimed. Use when the user types /dynamic-loop, says \"dynamic loop\", or asks to keep trying, fixing, optimizing or improving until something is true or a number has moved. Not for running something on a timer."
argument-hint: "<what should be true, or what should improve> | resume | status | stop"
hooks:
  Stop:
    - hooks:
        - type: command
          command: 'for d in "${CLAUDE_PROJECT_DIR}/.claude" "$HOME/.claude"; do f="$d/skills/dynamic-loop/scripts/loop.py"; if [ -f "$f" ]; then exec python3 "$f" hook; fi; done'
          timeout: 20
---

# Dynamic loop

A fixed loop settles its steps, its tools and its number of passes before it starts. A dynamic loop settles them while it runs. After each round you answer four questions from what just happened:

1. What is true now?
2. What is the most useful next move?
3. Which tool, method or helper fits that move?
4. Go again, wait, or stop?

It improves two things. The work gets better because only a proven gain is kept. The loop gets better because each run leaves lessons that the next one starts from.

`moves.md`, next to this file, has the steps for the harder moves. If one round is enough, stop after one.

The request: $ARGUMENTS

(If that line shows no request, or a literal dollar sign, the request is what the user wrote when they called this skill.)

- `resume`, or no request while this folder has an unfinished loop: run `loop.py resume` and go on from its log.
- No request and no unfinished loop: take the goal from the conversation and say what you took.
- `status`: run `loop.py status` and report it. Do not start work.
- `stop`: run `loop.py stop --reason asked --note "..."` and report where it stands.
- Anything else is the goal.

`loop.py` below means `python3 "<this skill's folder>/scripts/loop.py"`. The folder is the one this file is in: `${CLAUDE_SKILL_DIR}` where the harness fills that in. These are all its commands:

```
loop.py start --goal "..." [--check "command"] [--measure "command" --better higher|lower [--target N] [--min-gain N]] [--judge "what a fresh reader looks at"] [--protect FILE ...] [--rounds 30] [--hours 8] [--check-timeout 900]
loop.py round --did "..." --why "..." [--evidence "path or commit"] [--no-check "why"]
loop.py prove --broke "what you broke on purpose"
loop.py wait --for "..."
loop.py done --evidence "..." [--check-changed "why"] [--never-failed "why"]
loop.py stop --reason needs-user|unreachable|not-worth-it|limit|asked --note "..."
loop.py lesson ["..." --evidence "..." [--everywhere]] [--drop ID]
loop.py resume [ID] [--rounds MORE] [--hours MORE]
loop.py status [--all]
```

## Start

1. Say the goal in one sentence as something that will be true, and the smallest change that would make it true. If the request is vague, take the strictest sensible reading, say which, and go on.
2. Choose how it is judged before you touch anything.

	| The goal is | Use | Finished when |
	| --- | --- | --- |
	| Something true or false | `--check`, a command that passes only when the goal is met | it passes, after it was seen to fail |
	| Something to improve | `--measure`, a command whose last line ends with the number, and `--check` as a guard for what must not break | the target is met or, with no target, there is a real gain |
	| Something no command can tell | `--judge`, what a fresh reader would look at | a reader who has not seen your reasoning agrees |

	Test the real thing: the page, the file, the answer, not a stand-in for it. See "A check worth having".
3. For a measure, run it three times first. If the number moves by itself, set `--min-gain` above that noise, or make the measure steadier.
4. Open the loop. Protect the files that define success, such as the tests, so that passing means the work changed and not the test.

	```
	loop.py start --goal "Checkout works with an expired card" --check "npx vitest run tests/checkout.test.ts" --protect tests/checkout.test.ts
	loop.py start --goal "Search answers faster" --measure "python3 bench/search.py" --better lower --target 120 --min-gain 5 --check "pytest -q tests/search" --protect bench tests/search
	```

	It runs both once and prints the result you start from. The limits are 30 rounds and 8 hours. Change them with `--rounds` and `--hours` when the user gives a budget.
5. Read the lessons it prints. They come from earlier loops in this project. Use them, and drop one that this run shows to be wrong.

## A check worth having

A tautological test passes whatever the code does. In a loop it is worse than no test, because the loop will stop on it. Before you rely on a check, and for every test you write in a round:

- **Seen to fail.** Run a new test before the fix and read why it fails. `done` refuses a check that has never failed.
- **Notices a break.** Once it passes, break the real behaviour on purpose, run `loop.py prove --broke "..."`, then put it back. If the check does not notice, it is not testing that. Do this once for each behaviour the goal rests on.
- **Expected values come from outside the code.** Use the spec, a worked example, a known good output or a different way to compute it. Never copy what the code printed into the test, and never repeat the code's own formula there.
- **Tests what a user or caller would see.** Do not assert that a mock returned what you told it to, that a function was called, or that a constant has its value. Mock only what you cannot run, never the thing being tested.
- **Fewer and sharper.** Each test should fail for a bug that no other test catches. Delete one that cannot fail, and do not add tests to raise a count.

A measure can be gamed in the same way. Ask what would raise the number without helping anyone, and put that in the guard. Where you can, keep some cases aside, do not look at them during the loop, and run them once before `done`.

## Each round

1. **Look.** Read the last result in full. Check what else may have moved since: new commits, a new message from the user, a service that went down, a helper that finished.
2. **Decide.** Find the row that matches and make that move. Say it in one line: what you saw, so what you will do.
3. **Do one thing.** One change a round, small enough that its result has one explanation.
4. **Record.** Run `loop.py round --did "..." --why "..."`. It runs the check, keeps the log and warns you when results repeat. `--why` is what the last result showed. If the check is slow and this round could not change it, pass `--no-check "why"`.
5. **Keep or undo.** Keep what moved the check, or set a new best score. Undo the rest in full. A change that might help is not kept. With a measure, save the state at each new best, as a commit if commits are allowed and as a copy if not, so the next round always builds on the best one.

| The last round showed | Next move | Section in `moves.md` |
| --- | --- | --- |
| It got closer | Keep it and take the next smallest step | |
| No change, or worse | Undo it. Try a different cause, not a variation | |
| The same failure twice | Write down what both attempts assumed. Test that before another fix | Question the assumption |
| A failure you cannot explain | Stop changing things. Trace it back to the first place it goes wrong | Trace the failure |
| You cannot tell what happened | Fix how you observe it first: a log line, a smaller case, a screenshot | See what is happening |
| The score did not beat the best | Undo it. Look at where the score is lost before choosing the next idea | Move a number |
| Two or three ways could work | Try them side by side in separate copies and let the results choose | Compare the ways |
| Several pieces that do not depend on each other | Give each to a helper with its own copy, then review each result | Share the work |
| It is much bigger than it looked | Split it and take the riskiest unknown first | Break it down |
| Something outside changed | Re-read it. Drop every plan that rested on the old facts | |
| It depends on something still running | Do other useful work, then wait | |
| The next step cannot be undone, reaches other people, or needs something only the user has | Do everything else first, then stop with `needs-user` | |
| No new best for three rounds or more | Stop tuning. Question the approach, the measure, or a limit you took for granted | Question the assumption |
| It passed too easily | Suspect the check. Break the work on purpose and run `prove` | |
| The check passes | `prove` it once, look at the real thing yourself, then `done` | Look at the real thing |
| The goal cannot be met, or what is left costs more than it is worth | Stop and say so, with the evidence | |

Pick again every round. A run may debug, then measure, then build. When the row names a section, read that section of `moves.md` before you make the move, the first time that row comes up.

**Choosing the tool.** Start with the cheapest one that could prove you wrong: read, then run, then build. If a tool fails twice in the same way, change the tool, not the wording. Send bulk reading to a helper and keep its conclusion. When you are stuck, a reader who has not seen your reasoning is worth more than another attempt of your own.

## Waiting

Do other useful work first. When there is none, record the round with `--no-check "still running"` and wait in the way your harness allows:

- **It can wake you** when a background command ends (Claude Code does). Start a background command that ends when the thing happens, run `loop.py wait --for "..."` and end the turn. For something only time will bring, schedule a wake that runs this skill with `resume`.
- **It cannot.** Run the command in the foreground with a time limit. If it takes longer than the harness allows, run `loop.py wait --for "..."`, end the turn, and tell the user what you are waiting for and that calling this skill with `resume` goes on from here.

Never sit in a sleep loop checking. On waking, start at Look, because the world has moved.

## Ending

Do not end the turn while the loop is open and nothing is running. Some harnesses enforce this with a hook. In the others it is up to you. Close it one of these ways.

- **Met.** Look at the real thing, then run `loop.py done --evidence "what you looked at and saw"`. It runs the check again and refuses if it fails. When a mistake would be costly or hard to take back, first give a fresh helper a few minutes to break it. Give it the goal and the result, not your reasoning. Ask for the first few problems a real user would hit, each with a way to reproduce it. Fix those and leave the far-fetched ones for the report.
- **Not met.** Run `loop.py stop --reason <needs-user|unreachable|not-worth-it|limit|asked> --note "where it stands and what would unblock it"`.

Go back to the best state before you close a loop that has a measure.

An honest stop is a good result. These are not: weakening the check, special-casing its inputs, skipping a test, or redefining the goal so that it passes. If the check itself is wrong, say so, fix it as its own round and report it with `--check-changed`.

A plateau is not a reason to stop while cheap untried moves remain. A long run is not a reason either.

## Getting better at it

When a loop closes, ask what would have saved rounds. If the answer would help a later loop here, keep it:

```
loop.py lesson "Integration tests need the queue running, or they fail as a timeout" --evidence "rounds 3 to 5"
```

- Keep what is surprising, true beyond this one goal and backed by something that happened. Most runs teach one lesson or none.
- Write what to do, not what went wrong.
- Drop a lesson as soon as a run shows it is wrong. Wrong lessons cost more than missing ones.
- `--everywhere` is only for a lesson about the way of working, not about this project.

When the goal is to improve this loop, a prompt, a skill or an agent, treat it like any other work: a measure, a guard, cases kept aside, one change a round. Work on a copy, and let the user decide whether it replaces the original.

The loop may improve how it works. It may not loosen what holds it: do not edit `loop.py`, its state, its limits or its hook from inside a loop, and do not raise a limit the user set.

## Rules in every round

The user's words come first, with their instruction files (CLAUDE.md, AGENTS.md) and memory. Then this file.

- Settle a question by running something, not by asking. A value that can be changed later is not a question for the user. Pick the likeliest one, such as the one an error message suggests, go on, and list it in the report as something to check.
- Starting a loop is not permission to push, deploy, delete data, spend money, change a shared setting or message anyone. Do those only if the user asked for them.
- Leave work you did not make as you found it. Read a shared file again right before you change it, and change only your lines. Before the first change, make sure you can get back: a commit if commits are allowed, a copy if not.
- Fix the cause where it starts. Name the shape of the data before writing the logic around it. Prefer deleting to adding. The change should read as if the code had always been written that way.
- A result is proven, not proven, or unclear. Unclear is not a pass. When something passes too easily, suspect the check.
- You own what helpers return. Read the change yourself, not their summary. Give a helper the goal, what has already been ruled out and these rules. Only you run `loop.py`.
- After the conversation is summarized, run `loop.py status` and read the log before the next round.

Between rounds, write one line: the round, what it showed, what comes next.

## Report

Short, plain sentences. Lead with what is different for the user now, and whether the goal was met. Then:

- the result of the final check, or the score at the start and now, and what you looked at yourself
- how you know the check can fail
- the turns that mattered: where the evidence changed your mind, and what you tried and dropped
- what is left, and anything only they can do
- how many rounds it took, any lesson kept, and the path of the log
