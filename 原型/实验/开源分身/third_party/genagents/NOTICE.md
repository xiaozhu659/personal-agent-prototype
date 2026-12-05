# StanfordHCI/genagents source notice

Copyright (c) 2024 Joon Sung Park. Licensed under the adjacent MIT `LICENSE`.

Fixed commit: `96854071ef4c2d79c93144c973c7820722d52bab`.
The listed fixed-commit files matched the fetched `main` files byte-for-byte on 2026-12-04. No upstream code was executed.

| Preserved excerpt | Upstream path | Fixed commit SHA-256 | Use and changes in this experiment |
| --- | --- | --- | --- |
| `interaction_excerpt.py` | `genagents/modules/interaction.py` (`_utterance_agent_desc`, `run_gpt_generate_utterance`, `utterance`) | `437f6d59145a8ace8c75fe715fe435c1a03e6167023b45c4a0e0c59455f9f8b8` | Excerpt retained for review only. Runtime uses the current question, dialogue, and selected evidence; it does not call `get_self_description`, `chat_safe_generate`, or an embedding API. See `../../generate.py` and `../../prompts.py`. |
| `utterance_v1_excerpt.txt` | `simulation_engine/prompt_template/generative_agent/interaction/utternace/utterance_v1.txt` | `31ce47c3fa5ec444fa05aa5bb93fe5c3b8d1eba4aaf8c3a6d4414ece1b347b5a` | Background, dialogue, and next-utterance structure only. Confirmation, inference, unknown, evidence IDs, privacy, and decision limits are written in `../../prompts.py`. |
| `memory_retrieval_excerpt.py` | `genagents/modules/memory_stream.py` (`retrieve`, `extract_recency`, `extract_importance`, `extract_relevance`, `normalize_dict_floats`, `top_highest_x_values`) | `9e0cf67af6309104cf4aeff39fd87b12ba2fce534cb27290443ee2e9702c7447` | The normalized weighted-sum idea is adapted. `../../retrieval_v2.py` filters explicit scope and conditions first; `../../retrieval_ranking.py` uses pure-Python cosine and an injected vector provider. The evidence limit is 12. |

Adjacent license: [`LICENSE`](LICENSE). The excerpts are not runtime dependencies. The implementation contains no NumPy import and does not request embeddings from DeepSeek.
