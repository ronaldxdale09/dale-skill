# How to make each move

Read only the section your row names. It gives the steps for the round. When to go again, wait or stop comes from the skill.

- [Question the assumption](#question-the-assumption)
- [Trace the failure](#trace-the-failure)
- [See what is happening](#see-what-is-happening)
- [Move a number](#move-a-number)
- [Compare the ways](#compare-the-ways)
- [Share the work](#share-the-work)
- [Break it down](#break-it-down)
- [Look at the real thing](#look-at-the-real-thing)

## Question the assumption

For the same failure after two different fixes. The fixes are probably fine and something under both of them is wrong.

1. Write one sentence: what had to be true for either fix to work.
2. Find something you can observe that would look different if that sentence were false. Go and look at it. Change nothing yet.
3. Look at which cases fail, not only how many. If the same part is always on the losing side, find out what puts it there.
4. If the sentence was false, start again from what the failures have in common. If it was true, you have ruled out a cause. Log that and trace the failure.

## Trace the failure

For a failure you cannot explain.

1. Make it happen yourself, the way the user meets it. If it will not happen, tighten the conditions or build the trigger until it does. Do not fix what you have not seen fail.
2. List the causes that could produce exactly this. Check the recent changes to that part, because something that used to work was usually broken by one.
3. Pick the test that rules out the most causes at once, and run it. Repeat until one is left. When you do not know what a value is at some point, print it there. Do not reason about what it should be.
4. Show that this cause makes this failure: switch the cause off and see the failure go, switch it on and see it return.
5. Follow it back to the first place that goes wrong and fix it there. A guard further down is a fix only when the state it handles is allowed to happen.
6. If a cheap test can catch it, write the test first and see it fail. Then fix it, and run what you did in step 1 again.
7. Take out everything you added for causes that turned out wrong.

## See what is happening

For when you cannot tell what happened, or something runs and misbehaves without an error.

1. Capture it from the running thing: a log line, a screenshot, a recording of the requests, a profile when it is slow, a memory snapshot when it grows. Reading the source tells you what should happen, not what did.
2. Cut the capture down to the one part that matters: the call that takes the time, the request that goes wrong, the thing that never lets go. Give a large capture to a helper and keep its finding.
3. Test your explanation cheaply on the running thing before you believe it.
4. Name the file and line it comes from. Then pick the next move from the table.

## Move a number

For speed, size, cost, accuracy or a score.

1. Choose a case that shows the problem the user has, with data of a realistic size. If your case does not show it, fix the case first.
2. Settle one number, which direction is better, and the target. Use the user's target when there is one.
3. Build one command that prints the number last, for `--measure`. Run it several times and take the middle value, so that you know how much it moves by itself: that is `--min-gain`. Try it on an easy case and a hard one. If it cannot tell them apart, it measures the wrong thing. Have it print how much work it did and how many errors it met, because a fast run that did nothing also looks good.
4. Write down the starting number, and check that the tests that must keep passing do pass. From here, leave the command alone.
5. Find what limits the number now, and aim the change at that. "Load this later, because it holds up the first screen" is a reason. "Caching might help" is not.
6. Change one thing and measure it the same way. Keep it only if the number moved by more than it moves by itself and the tests still pass. Otherwise undo all of it.
7. After several misses in a row, change the kind of idea: remove work instead of speeding it up, put two near misses together, or read the source again.

Being right and simple comes before the number. Before you report a gain, say what made it, and rule out a warm cache, a smaller input or skipped work.

## Compare the ways

For two or three ways that could work, when running them would settle it.

1. Name the decision in one line. With nothing to decide, build the obvious one.
2. Decide what you will observe and what would make one way win, before you build.
3. Build the smallest throwaway of each, in its own folder away from the real code. No polish, no tests. For something people look at, put the versions side by side with labels.
4. Make them really different. Include one that is simpler than you would like.
5. Run each on the same input and write down what you saw. Then choose, say why, and build the winner properly in the real code. Do not promote the throwaway.

## Share the work

For pieces that do not depend on each other.

1. Split where the pieces do not touch the same files. If two of them must, do that part first yourself.
2. Give each helper its own copy to write in, and a brief that stands alone: the goal, its piece, what has been ruled out, how to check it, and what to send back.
3. Tell each one its limits: no pushing, deploying, deleting or messaging anyone, no questions to the user, and no checks beyond the ones in the brief. It makes choices that can be undone and says which it made.
4. Ask for one of three answers with evidence: it works, it has these problems, or it is blocked by this.
5. Start them all together. If one drops out or sends back no evidence, send that piece once more, then count it as missing. Missing is not a pass.
6. Read every change yourself, bring them in one at a time, and run the check after each.

## Break it down

For work that turned out much bigger than it looked.

1. Write what will be true at the end, roughly how much there is, and what could stop it.
2. Capture how things are now, so every later check compares old with new.
3. Split it into pieces that can each be finished and checked alone. Put the piece you know least about first: if the plan is going to fail, let it fail early.
4. Take most care where a step is hard to undo or many things depend on it, and least where it is easy to undo.
5. When the same change has to be made in many places, write a script that makes it and a check that finds what it missed.
6. Finish and check one piece before you start the next. Each is a round of its own.
7. At the end, check the whole thing, because pieces that work alone can break each other.

## Look at the real thing

For when the check passes.

1. Open what the user will open: load the page, run the command, read the file, read the stored value. A log that says "success", a helper's word, a build that finished or a new file date is not the thing itself.
2. Try it the way a user would, then once with something awkward: empty, very long, twice in a row, or interrupted halfway.
3. Read the whole change. Is every line needed for the goal? Take out the rest.
4. Break the work on purpose, run `loop.py prove --broke "..."` and see the check fail for that reason. Then put it back.
