# M4 WP6: evaluation of a local language model

**In progress, 27 December 2026.** The four candidate models are still being measured. Nothing in `dincharya/` was changed; inference in the bot stays off.

## Why loading failed or took minutes

**Not settled yet.** The graphics card and the context length were not the cause. The first version of this page named the memory of Windows as the cause.
A controlled load refuted that as the whole explanation: Qwen3 4B took 155 s with 3.2 GB free on Windows. During the slow loads that followed, the disk gave
8 MB/s for an unrelated file; two minutes later the disk ran at 400 MB/s and a larger model loaded in 13 s. Slow loads are slow disk reads. Why the disk is slow at those times is being measured.

| Suspected cause | Verdict | Evidence |
| --- | --- | --- |
| Graphics memory full | No | At most 4.2 of 6.1 GB in use, 5.0 GB free before each load, no allocation error in the log. A load that hung already had its weights on the card |
| Context too large | No | At 4,096 tokens the context takes 576 MB (Qwen3 4B) or 128 MB (Qwen3.5 4B), all on the card |
| Several models at once | No | The server was limited to one model, and the log shows one at a time |
| Memory inside WSL | No | 3.0 GB or more was available in every run |
| Memory of Windows | Contributes at most | At the first hang Windows had 0.6 GB free of 15.7 and held 3.8 GB compressed. WSL showed 5 GB available at that moment, but Windows had not backed it with real memory. Reading a file inside WSL ran at 25 MB/s, against 1,600 MB/s once Windows had 2.2 GB free |

Load times against the free memory of Windows (MB, sampled every 30 s):

| Model | Load | Free at the start | Lowest during the load |
| --- | --- | --- | --- |
| Qwen3 4B | 4.5 s | 2,071 | 2,071 |
| Qwen3.5 4B | 9.7 s | 1,810 | 1,810 |
| Gemma 4 E4B | 32 s | 2,284 | 1,171 |
| Qwen3 4B | 108 s | 1,873 | 858 |
| Qwen3.5 4B | 139 s | 1,926 | 1,564 |
| Qwen3.5 4B | 217 s | 1,910 | 1,009 |
| Qwen2.5 7B | 563 s | 2,178 | 693 |
| Qwen3.5 4B, twice | failed after 3 minutes | 1,600 and 1,017 | 875 and 1,017 |

The first calls of 594, 232 and 116 s were almost entirely these loads. The free memory at the start does not predict the time; what other programs take during the load does.
One more failure, at 06:49, followed a sleep of the laptop from 06:37 to 06:47.

Two things of this evaluation made it worse and are fixed or named: the server kept old prompts in system memory (2 GB in a minute, now off with `LLAMA_ARG_CACHE_RAM=0`),
and a clean-up that dropped cached model files every 30 seconds may have slowed loads that read the file in place.
