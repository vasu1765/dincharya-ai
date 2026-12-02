# CX-001 local intent checkpoint

This draft extends the daily dispatcher with a side-effect-free recognition
result. Existing authenticated routing, reviewed drafts and calendar gates
remain responsible for execution. The typed result identifies supported
reads, bounded civil creates, change/cancellation requests requiring rule
selection, lunar intent requiring qualification and unresolved input. It
extracts lunar month, paksha and tithi where explicit. A future preference
contract must be versioned and reviewed before recognition uses it.

The corpus is independently specified in tests/test_local_intent.py.
Among 21 synthetic examples, 12 resolved locally, eight requested
clarification and one remained unresolved. All 20 explicitly checked
parameter values matched. Eight additional negative or hypothetical
examples produced zero resolved write proposals. These figures describe
this small corpus, not a measured population accuracy.

Dispatcher tests exercised one create through the existing owner preview,
four negative requests with no model offer or draft, the existing lunar
qualification gate and the existing command and model contract regressions.
All locally resolved and clarified examples in those checks made zero
application model calls. The existing single fallback remains for
unresolved requests.

Focused commands, using a disposable Python environment with httpx 0.28.1,
psycopg 3.2.13 and python-telegram-bot 22.5:

    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p test_local_intent.py -v
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p test_release_2b_dispatch.py -v

The first command passed three tests and the second passed fourteen. No
application model, database, Telegram or Docker calls were used.

This is an incomplete CX-001 draft. English create grammar is narrow, Hindi
and Hinglish create coverage is limited, and ambiguous kal asks for a date.
Duration is extracted but withheld because the current preview contract does
not persist duration. Location and timezone extraction, broader relative
dates, parameterized lunar write requests, and more multilingual and
adversarial cases require follow-up. The registry is a bounded vocabulary,
and a typed, extensible handler registry still needs design and coverage.
Update and cancellation currently require selecting an owner-bound rule.
Lunar recognition is independent of permission to schedule.
