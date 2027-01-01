# M8 corrective release 1: lost messages and bills taken as routines (1 January 2027)

Code only on top of `dfbf65a`. No database step, so the order e0043 (M8), e0044 (M9) stays as it is.

## 1. Messages without a reply

On 31 December, between 14:08 and 14:34, 11 of 26 Telegram updates left no reply and no record (some can be button presses that leave none).

Cause: `dispatch` accepted a message only when its Telegram time was not later than the laptop's clock. That afternoon the clock of the
Linux system ran about 3 % slow and was set forward by about one second every 33 seconds (95 forward steps in the system journal). A message that
arrived while the clock was behind seemed to come from the future. It was acknowledged and dropped, without a reply or a log line.
The drop was reproduced with the installed release: with the clock one second behind, `/help` gets no reply (`RL-SLOW-CLOCK`).

It is not the defect of PR #75 (Telegram's message numbers starting lower after a quiet week). That draft leaves this check as it was.

Now: up to 50 seconds "from the future" is a fresh message, and its own time counts. Further ahead, or more than a minute late, nothing is done and
the reply says so. Whatever is not acted upon leaves `update=not_read reason=…` in the log, without any content. A press on a button that
nothing knows any more is answered too.

Known and accepted: when the clock stood still during sleep, a message sent in the first 50 seconds of that sleep can be handled on waking.

## 2. "Track the electricity bill" became a weekly routine

With routines on and bills off, the routine reader took the sentence. "Track electricity bill 2 times a week" became a routine even with bills on.

Now a sentence about a bill is never a routine. With bills off the reply says how to turn them on; with routines off a sentence
with a weekly goal gets the same kind of reply. A routine saved by mistake can still be stopped by its name.

## Evidence

Offline: `SwitchedOff` in `tests/test_vittiya.py`, `Gap` in `tests/test_reliability.py`. With the real worker on a disposable PostgreSQL and a simulated
Telegram: `RL-SLOW-CLOCK` and `VI-OFF`; both fail on `dfbf65a` and pass here. An independent Claude review found the plural and longer
wordings of bills and the unanswered presses; both are corrected and tested.
