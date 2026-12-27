# M4 WP6: evaluation of a local language model

**27 December 2026. No model passes for any use.** Nothing in `dincharya/` was changed; inference in the bot stays off, and using a model is the owner's decision.

## Selection

| Use | Smallest model that passes | Recommendation |
| --- | --- | --- |
| Sentences the parser does not understand | None | **No.** With the parser at `b8ba028` even an errorless model would add nothing |
| Learning goals from free text | None | **No.** The parser gets all 203 required cases right, the best model 46% |
| Assessing a learner's answer | None | **Not yet.** Qwen3.5 4B passed the first set (22 of 24) but not the independent one: 34 of 48, the mark is 40. It never called a wrong answer correct |
| Explaining a topic | None | **No.** Best 13 of 24 without a false statement; the mark is 22. In Hindi 1 of 8 |

If assessment is tried again: call the model only when the owner answers a question, check the returned verdict against the four allowed words, show it as a suggestion next to the reference
answer, and let the owner confirm. With the model off, the bot must behave as today.

## What a model adds after the parser

| Parser | Known, right | Unseen, right | Would reach a model | An errorless model adds | Qwen3.5 4B adds |
| --- | --- | --- | --- | --- | --- |
| `eeffd63` | 331 of 400 | 57 of 100 | 30 and 27 | 3 and 2 | 1 and 0, one unseen message made worse |
| `b8ba028` | 414 of 427 | 66 of 100 | 3 and 11 | 0 and 0 | 0 and 0, one unseen message made worse |

At `eeffd63` the others added 0 or 1 known and 0 unseen messages, and made 1 to 3 unseen and up to 10 known ones worse. What is still open needs fields that the typed intent does not have.
Repeat after a change of the parser (without `--provider` and the variables it needs no model and prints the first four columns):

    DINCHARYA_MODEL_MODE=live OLLAMA_EVAL_MODEL=qwen3.5:4b-q4_K_M OLLAMA_EVAL_CTX=4096 OLLAMA_EVAL_PROMPT=examples \
      python -B scripts/model-eval.py --provider ollama_provider:ask --check ollama_provider:supported --only corpus unseen

## Comparison

Ollama 0.40.26 inside WSL, RTX 4050 6 GB, one model, one request at a time, thinking off, temperature 0. Every known message with a typed outcome counts, whether or not the parser handles it:
123 to be understood, 273 that need a question or a refusal. Context 4,096 with 14 examples as separate messages; see below for 2,048.

| | Qwen3 4B | Qwen3.5 4B | Qwen3 1.7B | Qwen2.5 3B (baseline) |
| --- | --- | --- | --- | --- |
| Intent right | 29% | 57% | 34% | 71% |
| Everything right | 28% | 41% | 24% | 47% |
| Title, day, clock right, of all | 24, 24, 24% | 47, 49, 52% | 20, 25, 22% | 71, 65, 77% |
| The same, of those drafted | 96, 92, 96% | 81, 84, 89% | 77, 75, 85% | 81, 77, 87% |
| Notification right, of 9 | 3 | 8 | 6 | 9 |
| English, Hindi, Hinglish right | 28, 33, 21% | 42, 46, 32% | 17, 33, 36% | 55, 29, 43% |
| Conversations right, of 27 | 5 | 5 | 3 | 12 |
| Asked when a question was due | 96% | 92% | 77% | 55% |
| Wrong guess instead | 4% | 8% | 23% | 45% |
| Valid JSON; accepted by the typed check | 100; 100% | 100; 98% | 100; 99% | 100; 80% |
| Unseen: everything right, of 20; wrong guesses, of 80 | 2; 9 | 5; 7 | 4; 18 | 6; 33 |
| Learning goals right, known; unseen | 46; 58% | 31; 40% | 4; 5% | 22; 18% |
| Assessments right, of 24 | 18 | 22 | 11 | 9 |
| Called correct although wrong; partly right | 0; 0 | 0; 1 | 0; 1 | 1; 0 |
| **Independent set**: assessments right, of 48 | 26 | **34** | 23 | 14 |
| of these English, Hindi, Hinglish (16 each) | 7, 11, 8 | 12, 13, 9 | 9, 8, 6 | 5, 5, 5 |
| Called correct although wrong; partly right | 0; 0 | 0; 0 | 2; 0 | 3; 2 |
| Independent set: explanations in the right language and length, of 24 | 23 | 24 | 18 | 21 |
| Explanations without a false statement, of 24 | 13 | 13 | 11 | 7 |
| of these English, Hindi, Hinglish (8 each) | 7, 1, 5 | 5, 1, 7 | 6, 1, 4 | 7, 0, 0 |
| Explanations in the right language and length | 24 | 24 | 17 | 24 |
| Seconds per message: median, 95%, longest warm | 0.9, 1.1, 1.6 | 1.3, 1.8, 3.5 | 0.6, 1.2, 1.5 | 0.7, 1.0, 1.6 |
| Seconds per assessment; explanation (median) | 0.4; 3.6 | 1.3; 3.6 | 0.3; 1.0 | 0.5; 1.9 |
| Cold start: healthy disk; slow disk | 7.5; 165 s | 7 to 11 (load); 231 s | 6; 94 s | 3 (load); 199 s |
| Peak graphics memory | 3.1 GB | 3.8 GB | 1.7 GB | 2.2 GB |
| Peak memory of the model server | 2.7 GB | 2.9 GB | 0.9 GB | 0.8 GB |
| Lowest available in WSL; free in Windows | 4.7; 0.6 GB | 3.0; 0.3 GB | 4.6; 1.0 GB | 4.7; 0.4 GB |

Windows memory includes everything else on the laptop. Claude graded these explanations ([grades](../evidence/m4-model-grades.md)); the author of the prompts also graded.
The independent set was written by somebody else, run once per model and not read by the author of the prompts. Its explanations are not graded yet. Two of its 48 answers expect "unsure",
which the script never counts as right, so 46 is the most possible.
At a context of 2,048 the examples had to become one line each (1,360 to 1,510 tokens). Then only 2, 28, 4 and 2% were right, in the order of the table: every model measurably needs 4,096 for sentences.
Learning, assessments and explanations ran at 2,048. No answer was cut for lack of context; Qwen3 4B reached the output limit in 5 learning cases.

**Effect on the bot** (`scripts/model-worker-delay.py`, disposable environment, Qwen3.5 4B answering 96 questions without a pause): reminders 0.90 and 0.34 s late, against 0.21 and 0.34 s without a model;
replies 50 ms against 57 ms; database query below 1 ms in both. Two reminders each show no harm, not a precise figure. A load during a slow phase of the disk was not tested.

**Typical errors.** "Neither date" became a bill copied from an example; पौने सात (6:45) became 19:30; "12/01/2027" was read month first; a price up and down 20% was "back to $100" (1.7B);
day and night were explained with milk and tea (Qwen2.5 3B); Lok Sabha was called the smaller house (Qwen3 4B).

## Second learning set, graded independently

Written and graded by an agent that did not write the prompts; model names were hidden while grading. `tests/corpus/adhyayan-eval-2.json`. Do not tune a prompt on it.

| Explanations, right of 24 (mark 22) | All | English / Hindi / Hinglish, of 8 | With a false statement |
| --- | --- | --- | --- |
| Qwen3.5 4B | 13 | 6 / 2 / 5 | 9 |
| Qwen3 4B | 11 | 6 / 3 / 2 | 11 |
| Qwen2.5 3B | 4 | 4 / 0 / 0 | 13 |
| Qwen3 1.7B | 2 | 2 / 0 / 0 | 12 |

Qwen3.5 4B agreed on 34 of 48 assessments. Of the 14 others, 8 were half-right answers called wrong, 4 correct answers were marked down, and 2 were
undecidable, one of which it called correct. It called no wrong answer correct. Two or three of the 14 verdicts can be argued; the mark of 40 is missed either way.

## Why loading failed or took minutes

**The laptop's disk was slow at those times. Why the disk becomes slow is not settled.** An earlier version of this page blamed the free memory of Windows; measurements refuted that.
The first calls of 594, 232 and 116 s were almost entirely loading: a model of 2.5 to 4.7 GB is read from the disk.

| Suspected cause | Verdict | Evidence |
| --- | --- | --- |
| Graphics memory full | No | At most 4.2 of 6.1 GB in use, no allocation error in the log |
| Context too large | No | At 4,096 tokens it takes 576 MB (Qwen3 4B) or 128 MB (Qwen3.5 4B). The same model loaded slowly at 2,048 (155 and 208 s) and quickly at 4,096 (4.5 s) |
| Several models at once | No | The log shows one model at a time. Two at once were not tested |
| Memory of WSL | No | 3.0 GB or more was available in every run |
| Memory of Windows | Not by itself | Qwen3 4B loaded in 7.6 s with 251 MB free, and in 155 s with 3,200 MB free |
| Other programs in WSL | No | During a slow load the model server was the only notable reader |
| Antivirus scan, page file, disk errors | No sign | Last scan ended at 01:55; page file 4 of 24 GB at most; no disk error in the Windows log |
| **Speed of the disk** | **Yes** | Healthy: 200 to 400 MB/s, 0.5 to 2 ms per read, loads of 4 to 11 s. Slow: 25 to 30 MB/s, 60 to 400 ms per read, loads of 108 to 563 s |

The slow state lasts many minutes and can start without a load: reads became slow from 11:18 UTC, the load began after 11:26. Three slow phases began about 20 minutes after the charger was
connected, others did not. One began seconds after another job started 11 test processes, but the suite at 11:00 had no effect. The temperature of the drive needs administrator rights to read.
In practice: load the model once and keep it loaded, or accept a first answer that can take four minutes. Never let a reply wait for it.

The server also kept old prompts in system memory (2 GB in a minute). `LLAMA_ARG_CACHE_RAM=0` turns that off and is needed on this laptop.

## Appendix

Digests: `qwen3:4b-instruct-2507-q4_K_M` 0edcdef34593 (the same as `qwen3:4b-instruct`; plain `qwen3:4b` always thinks), `qwen3.5:4b-q4_K_M` d8b0f5e9760c, `qwen3:1.7b` 8f68893c685c, `qwen2.5:3b` 357c53fb659c.
Earlier runs, not repeated: Gemma 4 E4B 24 of 24 assessments, 23 of 24 explanations, 4.2 GB, 8 s per explanation; Qwen2.5 7B 13 of 24 assessments, 4.1 GB.
Gemma 4 is the only model near the mark for explanations. Qwen3.5 with thinking on left 9 of 24 explanations empty at 62 s each.
Three prompt variants were tried, only on the known corpus. The private server is in `~/ollama-eval`: `scripts/serve.sh` starts it; deleting the folder removes everything.
