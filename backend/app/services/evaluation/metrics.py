"""Evaluation and agreement metrics, implemented from their definitions so every denominator is explicit."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence

import numpy as np


def binary_report(y_true: Sequence[str], y_pred: Sequence[str | None], positive: str = "OK", negative: str = "BAD") -> dict:
    """Metrics over items with a known true label.

    Denominators:
    - evaluated: every item with a human OK/BAD label that was held out.
    - covered: the subset where the model committed to a label (not uncertain). coverage = covered / evaluated.
    - accuracy, precision, recall and F1 are computed over covered items only;
      `accuracy_all` counts uncertain predictions as wrong (denominator = evaluated).
    """
    evaluated = len(y_true)
    pairs = [(t, p) for t, p in zip(y_true, y_pred, strict=True) if p is not None]
    covered = len(pairs)
    tp = sum(1 for t, p in pairs if t == positive and p == positive)
    tn = sum(1 for t, p in pairs if t == negative and p == negative)
    fp = sum(1 for t, p in pairs if t == negative and p == positive)
    fn = sum(1 for t, p in pairs if t == positive and p == negative)

    def div(a: float, b: float) -> float | None:
        return round(a / b, 4) if b else None

    def prf(tp_: int, fp_: int, fn_: int) -> dict:
        precision = div(tp_, tp_ + fp_)
        recall = div(tp_, tp_ + fn_)
        f1 = (
            round(2 * precision * recall / (precision + recall), 4)
            if precision is not None and recall is not None and (precision + recall) > 0
            else None
        )
        return {"precision": precision, "recall": recall, "f1": f1, "support": tp_ + fn_}

    per_class = {positive: prf(tp, fp, fn), negative: prf(tn, fn, fp)}
    f1s = [v["f1"] for v in per_class.values() if v["f1"] is not None]
    return {
        "evaluated": evaluated,
        "covered": covered,
        "uncertain": evaluated - covered,
        "coverage": div(covered, evaluated),
        "accuracy": div(tp + tn, covered),
        "accuracy_all": div(tp + tn, evaluated),
        "confusion": {"tp": tp, "tn": tn, "fp": fp, "fn": fn, "positive": positive},
        "per_class": per_class,
        "macro_f1": round(sum(f1s) / len(f1s), 4) if len(f1s) == 2 else None,
    }


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion. Better than p ± 1.96·sqrt(p(1-p)/n) for small n or p near 0/1:
    it never leaves [0, 1] and does not collapse to a zero-width interval when all answers are right."""
    if n == 0:
        return None
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def calibration(confidences: Sequence[float], correct: Sequence[bool], bins: int = 5) -> list[dict]:
    """Accuracy per confidence bin (only covered predictions). Well calibrated: accuracy ~ mean confidence."""
    edges = np.linspace(0.5, 1.0, bins + 1)
    out = []
    conf = np.asarray(confidences, dtype=float)
    corr = np.asarray(correct, dtype=bool)
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        mask = (conf >= lo) & ((conf < hi) if i < bins - 1 else (conf <= hi))
        n = int(mask.sum())
        out.append(
            {
                "bin": [round(float(lo), 2), round(float(hi), 2)],
                "count": n,
                "mean_confidence": round(float(conf[mask].mean()), 4) if n else None,
                "accuracy": round(float(corr[mask].mean()), 4) if n else None,
            }
        )
    return out


def cohens_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float | None:
    """Agreement between two raters on the same items, corrected for chance. kappa = (po - pe) / (1 - pe)."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if pe >= 1:
        return 1.0 if po == 1 else None
    return round((po - pe) / (1 - pe), 4)


def fleiss_kappa(item_counts: Sequence[dict[Hashable, int]]) -> dict:
    """Fleiss' kappa for many raters, generalised to a varying number of raters per item.

    For item i with n_i >= 2 ratings: P_i = (sum_j n_ij^2 - n_i) / (n_i (n_i - 1)).
    P_bar = mean P_i, p_j = share of all ratings in category j, P_e = sum p_j^2, kappa = (P_bar - P_e) / (1 - P_e).
    Items with fewer than two ratings are excluded (they carry no agreement information).
    """
    items = [c for c in item_counts if sum(c.values()) >= 2]
    if not items:
        return {"kappa": None, "items": 0, "ratings": 0}
    p_items = []
    totals: Counter = Counter()
    for counts in items:
        n_i = sum(counts.values())
        p_items.append((sum(v * v for v in counts.values()) - n_i) / (n_i * (n_i - 1)))
        totals.update(counts)
    total = sum(totals.values())
    p_bar = sum(p_items) / len(p_items)
    p_e = sum((v / total) ** 2 for v in totals.values())
    kappa = None if p_e >= 1 else round((p_bar - p_e) / (1 - p_e), 4)
    return {"kappa": kappa, "items": len(items), "ratings": total, "observed_agreement": round(p_bar, 4), "expected_agreement": round(p_e, 4)}
