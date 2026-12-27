# M4 WP6: evaluation of a local language model

**In progress, 27 December 2026.** The four candidate models are still being measured. Nothing in `dincharya/` was changed; inference in the bot stays off.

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

The slow state lasts many minutes and starts without a load: on 27 December the reads became slow from 11:18 UTC, the slow load began after 11:26. It began on mains power, three times
about 20 minutes after the charger was connected, and was absent during 40 minutes on battery. Heat while charging would fit; two cases do not fit (06:34 and 10:01), and the temperature of the
drive can only be read with administrator rights. In practice: load the model once and keep it loaded, or accept a first answer that can take minutes, never let a reply wait for it.

The server also kept old prompts in system memory (2 GB in a minute). `LLAMA_ARG_CACHE_RAM=0` turns that off and is needed on this laptop.
