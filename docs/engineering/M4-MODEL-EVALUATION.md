# M4 WP6: evaluation of a local language model

**In progress, 27 December 2026.** Numbers of the four candidate models are being measured. Nothing in `dincharya/` was changed; inference in the bot stays off.

## Why loading failed or took minutes

| Suspected cause | Verdict | Evidence |
| --- | --- | --- |
| Graphics memory full | No | At most 4.2 of 6.1 GB in use; 5.0 GB free before every load; no allocation error in any log |
| Context too large | No | Context memory at 4,096 tokens: 576 MB (Qwen3 4B), 128 MB (Qwen3.5 4B) |
| Several models at once | No | One model at a time was enforced, and the log shows one |
| **Memory of Windows, not of WSL** | **Yes** | WSL still showed 4 to 5 GB available, while Windows had 0.6 to 1.6 GB free of 15.7 |
