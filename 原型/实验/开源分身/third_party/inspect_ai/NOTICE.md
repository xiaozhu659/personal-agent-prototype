# UKGovernmentBEIS/inspect_ai source notice

Copyright (c) 2024 UK AI Security Institute. Licensed under the adjacent MIT `LICENSE`.

Fixed commit: `0a915cb47c4c8bd172225399b8af29888dbd7422`.
The selected fixed-commit file and its `main` counterpart matched byte-for-byte on 2026-12-04. No upstream code was executed.

| Preserved excerpt | Upstream path | Fixed commit SHA-256 | Use and changes in this experiment |
| --- | --- | --- | --- |
| `grouped_excerpt.txt` | `src/inspect_ai/scorer/_metrics/grouped.py` (`grouped`) | `ee7ad476f7df593bc59136dc6b09f3aaec642f6943c3617ac3003bab0f98867d` | The grouping and deterministic key-order idea informs the self-written `../../report.py`. The runtime removes `Metric`, `SampleScore`, NumPy and forced aggregate scores; missing keys become an `未评` group. It separately counts unreviewed, generation failures, fallbacks and four model outcomes. |

Adjacent license: [`LICENSE`](LICENSE). The excerpt is documentation only and is not imported by the experiment.
