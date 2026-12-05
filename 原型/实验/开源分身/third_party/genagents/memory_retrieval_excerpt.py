# Copyright (c) 2024 Joon Sung Park. MIT License; see adjacent LICENSE and NOTICE.md.
# Short excerpt from MemoryStream.retrieve and its normalization helpers.
# The running implementation is retrieval_v2.py; this excerpt is not imported.

def normalize_dict_floats(values, target_min=0.0, target_max=1.0):
    low, high = min(values.values()), max(values.values())
    if high == low:
        return {key: (target_min + target_max) / 2 for key in values}
    return {key: (value - low) * (target_max - target_min) / (high - low) + target_min
            for key, value in values.items()}


def weighted_memory_score(recency, relevance, importance, weights=(0.0, 1.0, 0.5)):
    recency_w, relevance_w, importance_w = weights
    return {key: recency_w * recency[key] + relevance_w * relevance[key]
            + importance_w * importance[key] for key in relevance}

# Upstream retrieves the top n_count by the combined score. This project caps it at 12.
