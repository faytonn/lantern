"""Simulate annotation strategies on the synthetic demo and compare how fast each one makes the data trustworthy.

    python scripts/simulate_annotation.py                      # q-climate, all-MiniLM-L6-v2
    python scripts/simulate_annotation.py --question q-tcp --model lantern/hashing-384

The demo's answers carry a hidden template category (_synthetic_truth). The simulated annotator is perfect at the
answer level: correct -> OK; incorrect, ambiguous, irrelevant -> BAD. Strategies differ only in WHICH answers
the annotator looks at and how many labels one decision produces.

  sequential  label answers in file order, one per decision
  random      label answers in random order, one per decision
  active      label the answer the review queue ranks first (uncertainty, conflict, density), one per decision
  cluster     one decision = read 5 random members of the largest unlabelled cluster and give the whole cluster
              their majority label (fast, but wrong for the impure part of a cluster); outliers one by one after

After every checkpoint the weighted-kNN predictor (default parameters) fills in the rest. Reported, over ALL answers:
  label_error   share of human labels that disagree with the truth (only the cluster strategy makes errors)
  final_acc     share of all answers whose final status (human label, else confident prediction) is right;
                answers left uncertain count as wrong
  coverage      share of all answers that have a human label or a confident prediction
Results go to docs/experiments/annotation-strategies.md.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.services.clustering.algorithms import cluster  # noqa: E402
from app.services.embeddings.encoders import HASHING_MODEL_NAME, HashingEncoder  # noqa: E402
from app.services.evaluation import knn  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
CHECKPOINTS = [5, 10, 20, 40, 80, 160]
PEEK = 5


def load(question: str):
    data = json.loads((ROOT / "datasets/demo/lantern_demo.json").read_text(encoding="utf-8"))
    q = next(x for x in data["questions"] if x["id"] == question)
    texts = [a["text"] for a in q["answers"]]
    truth = np.array(["OK" if a["_synthetic_truth"] == "correct" else "BAD" for a in q["answers"]])
    return q["text"], texts, truth


def embed(texts: list[str], model: str) -> np.ndarray:
    if model == HASHING_MODEL_NAME:
        return HashingEncoder().encode(texts)
    from sentence_transformers import SentenceTransformer

    m = SentenceTransformer(model)
    return m.encode(texts, batch_size=64, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False).astype(np.float32)


def evaluate(matrix, truth, labels: dict[int, str], params) -> dict:
    n = len(truth)
    rows = np.array(sorted(labels), dtype=int)
    ref_labels = np.array([labels[r] for r in rows])
    final = np.array([None] * n, dtype=object)
    for r in rows:
        final[r] = labels[r]
    rest = np.array([i for i in range(n) if i not in labels], dtype=int)
    if len(rows) and len(rest):
        for i, p in zip(rest, knn.predict(matrix, rest, rows, ref_labels, params, exclude_self=False), strict=True):
            final[i] = p.label
    decided = np.array([f is not None for f in final])
    right = np.array([f == t for f, t in zip(final, truth, strict=True)])
    human_wrong = sum(1 for r in rows if labels[r] != truth[r])
    return {
        "labels": len(rows),
        "label_error": round(human_wrong / len(rows), 3) if len(rows) else 0.0,
        "coverage": round(float(decided.mean()), 3),
        "final_acc": round(float(right.mean()), 3),
    }


def run_one_by_one(order_fn, matrix, truth, params) -> list[dict]:
    labels: dict[int, str] = {}
    out, decisions = [], 0
    while decisions < CHECKPOINTS[-1]:
        i = order_fn(labels)
        if i is None:
            break
        labels[i] = truth[i]
        decisions += 1
        if decisions in CHECKPOINTS:
            out.append({"decisions": decisions, **evaluate(matrix, truth, labels, params)})
    return out


def active_order(matrix, params):
    n = matrix.shape[0]

    def pick(labels: dict[int, str]) -> int | None:
        rest = np.array([i for i in range(n) if i not in labels], dtype=int)
        if not len(rest):
            return None
        if len(labels) < 2:  # nothing to be uncertain about yet: start in the densest region
            sims = matrix[rest] @ matrix[rest].T
            return int(rest[np.argmax((sims >= 0.6).sum(axis=1))])
        rows = np.array(sorted(labels), dtype=int)
        preds = knn.predict(matrix, rest, rows, np.array([labels[r] for r in rows]), params, exclude_self=False)
        unlabelled = matrix[rest]
        density = ((unlabelled @ unlabelled.T) >= 0.6).sum(axis=1)
        density = density / max(1, density.max())
        score = [0.45 * (1 - p.confidence if p.support_ok + p.support_bad > 0 else 1) + 0.25 * p.conflicting + 0.2 * d for p, d in zip(preds, density, strict=True)]
        return int(rest[int(np.argmax(score))])

    return pick


def run_cluster(matrix, truth, clusters, params, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    labels: dict[int, str] = {}
    out = []
    groups = sorted((c for c in set(clusters.tolist()) if c >= 0), key=lambda c: -int((clusters == c).sum()))
    outliers = [i for i in range(len(truth)) if clusters[i] < 0]
    queue = [("cluster", c) for c in groups] + [("one", i) for i in outliers]
    for decisions, (kind, item) in enumerate(queue, start=1):
        if kind == "cluster":
            members = np.where(clusters == item)[0]
            peek = rng.choice(members, size=min(PEEK, len(members)), replace=False)
            vote = "OK" if (truth[peek] == "OK").sum() * 2 > len(peek) else "BAD"
            for m in members:
                labels[int(m)] = vote
        else:
            labels[int(item)] = truth[item]
        if decisions in CHECKPOINTS:
            out.append({"decisions": decisions, **evaluate(matrix, truth, labels, params)})
        if decisions >= CHECKPOINTS[-1]:
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--question", default="q-climate")
    ap.add_argument("--model", default="sentence-transformers/all-MiniLM-L6-v2")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(ROOT / "docs/experiments/annotation-strategies.md"))
    args = ap.parse_args()

    t0 = time.time()
    qtext, texts, truth = load(args.question)
    matrix = embed(texts, args.model)
    params = knn.resolve_params(None)
    clusters = cluster(matrix, "hdbscan", {"min_cluster_size": "auto", "min_samples": 5, "space": "umap", "umap_dimensions": 10}, seed=42).labels
    n = len(truth)
    rng = np.random.default_rng(args.seed)
    random_order = list(rng.permutation(n))

    results = {
        "sequential": run_one_by_one(lambda lab: next((i for i in range(n) if i not in lab), None), matrix, truth, params),
        "random": run_one_by_one(lambda lab: next((int(i) for i in random_order if int(i) not in lab), None), matrix, truth, params),
        "active": run_one_by_one(active_order(matrix, params), matrix, truth, params),
        "cluster": run_cluster(matrix, truth, clusters, params, args.seed),
    }
    base = round(float((truth == "OK").mean()), 3)
    lines = [
        "# Annotation strategies: sequential vs random vs active vs cluster-bulk",
        "",
        f"Generated by `backend/scripts/simulate_annotation.py` on {time.strftime('%Y-%m-%d')} "
        f"in {time.time() - t0:.0f} s. Question **{args.question}** (“{qtext}”), {n} synthetic answers, "
        f"model `{args.model}`, {len(set(clusters.tolist()) - {-1})} HDBSCAN clusters, kNN defaults "
        f"(k={params['k']}, similarity ≥ {params['similarity_threshold']}, confidence ≥ {params['confidence_threshold']}).",
        "",
        f"Truth: OK = template category *correct* ({base:.1%} of answers); everything else is BAD. "
        "The annotator never errs on a single answer; the cluster strategy labels a whole cluster after reading "
        f"{PEEK} random members, so its errors come from impure clusters. **These are synthetic answers built from "
        "templates, so clusters are cleaner than real data would be.**",
        "",
        "Columns: `decisions` = human actions; `labels` = answers that received a human label; `label_error` = share of "
        "human labels that are wrong; `coverage` = answers with a human label or a confident prediction / all answers; "
        "`final_acc` = answers whose final status is right / all answers (uncertain counts as wrong).",
        "",
        "| strategy | decisions | labels | label_error | coverage | final_acc |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, rows in results.items():
        for r in rows:
            lines.append(f"| {name} | {r['decisions']} | {r['labels']} | {r['label_error']:.3f} | {r['coverage']:.3f} | {r['final_acc']:.3f} |")
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[-(sum(len(v) for v in results.values()) + 2):]))
    print(f"\nwritten to {out}")


if __name__ == "__main__":
    main()
