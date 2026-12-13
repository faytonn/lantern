"""Weighted k-nearest-neighbour correctness prediction (pure numpy, no database).

Human OK/BAD labels are reference examples. For each answer:
  1. take the k most cosine-similar references whose similarity >= similarity_threshold
     (computed on the original high-dimensional embeddings, never on 2D coordinates);
  2. each neighbour votes for its label with weight = similarity ** weight_power;
  3. confidence = Laplace-smoothed vote share of the winning label:
         (w_winner + prior / 2) / (w_ok + w_bad + prior)
     The prior acts as one imaginary neighbour split evenly between OK and BAD, so a single neighbour can
     never produce near-certain confidence, while many agreeing neighbours approach 1.0;
  4. the prediction is reported as uncertain when confidence < confidence_threshold or when the minority
     label holds at least `conflict_share` of the vote weight (a conflicting neighbourhood).
Semantic similarity is a heuristic for correctness, not proof; the holdout metrics measure how good it is here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

OK, BAD = "OK", "BAD"

DEFAULT_PARAMS: dict[str, Any] = {
    "k": 10,
    "similarity_threshold": 0.5,
    "confidence_threshold": 0.7,
    "min_examples": 5,
    "weight_power": 1.0,
    "prior": 1.0,
    "conflict_share": 0.3,
    "holdout": "loo",  # loo = leave-one-out over manual labels; or a fraction like 0.2 for a seeded split
    "seed": 42,
}


def resolve_params(overrides: dict[str, Any] | None) -> dict[str, Any]:
    params = dict(DEFAULT_PARAMS)
    for key, value in (overrides or {}).items():
        if key not in params:
            raise ValueError(f"Unknown evaluation parameter '{key}'")
        params[key] = value
    if not 1 <= int(params["k"]) <= 200:
        raise ValueError("k must be between 1 and 200")
    for key in ("similarity_threshold", "confidence_threshold", "conflict_share"):
        if not 0 <= float(params[key]) <= 1:
            raise ValueError(f"{key} must be between 0 and 1")
    if params["holdout"] != "loo" and not 0 < float(params["holdout"]) < 1:
        raise ValueError("holdout must be 'loo' or a fraction between 0 and 1")
    return params


@dataclass
class Prediction:
    label: str | None  # OK, BAD, or None (no committed prediction)
    confidence: float
    support_ok: float
    support_bad: float
    conflicting: bool
    reason: str  # confident | low_confidence | conflicting | no_similar_reference | insufficient_references
    neighbours: list[tuple[int, float, str]] = field(default_factory=list)  # (reference row, similarity, label)

    @property
    def raw_label(self) -> str | None:
        if self.support_ok == self.support_bad == 0:
            return None
        return OK if self.support_ok >= self.support_bad else BAD


def predict(
    matrix: np.ndarray,
    targets: np.ndarray,
    ref_rows: np.ndarray,
    ref_labels: np.ndarray,
    params: dict[str, Any],
    exclude_self: bool = True,
    chunk: int = 1024,
) -> list[Prediction]:
    """Predict labels for `targets` (row indices into matrix) from references (row indices + labels).

    exclude_self: a target that is itself a reference never votes for itself (leave-one-out).
    """
    k = int(params["k"])
    sim_t = float(params["similarity_threshold"])
    conf_t = float(params["confidence_threshold"])
    power = float(params["weight_power"])
    prior = float(params["prior"])
    conflict_share = float(params["conflict_share"])

    if len(ref_rows) < int(params["min_examples"]):
        return [Prediction(None, 0.0, 0.0, 0.0, False, "insufficient_references") for _ in targets]

    refs = matrix[ref_rows]
    is_ok = ref_labels == OK
    out: list[Prediction] = []
    for start in range(0, len(targets), chunk):
        rows = targets[start : start + chunk]
        sims = matrix[rows] @ refs.T  # cosine similarity: rows are unit vectors
        if exclude_self:
            same = rows[:, None] == ref_rows[None, :]
            sims[same] = -np.inf
        kk = min(k, sims.shape[1])
        top = np.argpartition(-sims, kk - 1, axis=1)[:, :kk]
        for i in range(len(rows)):
            cand = top[i][np.argsort(-sims[i, top[i]])]
            cand = cand[sims[i, cand] >= sim_t]
            if len(cand) == 0:
                out.append(Prediction(None, 0.0, 0.0, 0.0, False, "no_similar_reference"))
                continue
            s = sims[i, cand]
            w = np.power(np.clip(s, 0, 1), power)
            w_ok = float(w[is_ok[cand]].sum())
            w_bad = float(w[~is_ok[cand]].sum())
            total = w_ok + w_bad
            winner = OK if w_ok >= w_bad else BAD
            confidence = (max(w_ok, w_bad) + prior / 2) / (total + prior)
            conflicting = total > 0 and min(w_ok, w_bad) / total >= conflict_share
            neighbours = [(int(ref_rows[c]), round(float(v), 4), str(ref_labels[c])) for c, v in zip(cand, s, strict=True)]
            if conflicting:
                reason, label = "conflicting", None
            elif confidence < conf_t:
                reason, label = "low_confidence", None
            else:
                reason, label = "confident", winner
            out.append(Prediction(label, round(confidence, 4), round(w_ok, 4), round(w_bad, 4), conflicting, reason, neighbours))
    return out
