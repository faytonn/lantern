"""Semantic clustering on embedding representations (never on the 2D display coordinates).

Default: HDBSCAN on a 10-dimensional UMAP reduction of the cosine embedding space. Density-based clustering
works poorly directly in 384 dimensions because distances concentrate (every point looks roughly equally far
from every other), so a moderate, neighbourhood-preserving reduction is applied first. The 2D projection is not
reused for this: it is tuned for display and discards too much structure.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import numpy as np

ALGORITHMS = ("hdbscan", "kmeans", "agglomerative")
SPACES = ("umap", "embedding")

DEFAULTS: dict[str, dict[str, Any]] = {
    "hdbscan": {"min_cluster_size": "auto", "min_samples": 5, "space": "umap", "umap_dimensions": 10},
    "kmeans": {"n_clusters": 8, "space": "embedding"},
    "agglomerative": {"n_clusters": 8, "linkage": "average", "space": "embedding"},
}


@dataclass
class ClusterResult:
    labels: np.ndarray  # -1 = outlier / noise
    probabilities: np.ndarray
    parameters: dict[str, Any]


def resolve_parameters(algorithm: str, overrides: dict[str, Any] | None) -> dict[str, Any]:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"Unknown clustering algorithm '{algorithm}'")
    params = dict(DEFAULTS[algorithm])
    for key, value in (overrides or {}).items():
        if key not in params:
            raise ValueError(f"Parameter '{key}' is not supported by {algorithm}")
        params[key] = value
    if params["space"] not in SPACES:
        raise ValueError(f"Unknown clustering space '{params['space']}'")
    return params


def _feature_space(matrix: np.ndarray, params: dict[str, Any], seed: int) -> np.ndarray:
    n = matrix.shape[0]
    if params["space"] == "umap" and n > 20:
        os.environ.setdefault("NUMBA_CACHE_DIR", "/tmp/numba-cache")
        import umap

        dims = int(min(params.get("umap_dimensions", 10), n - 2))
        from app.services.projections.reducers import umap_stability_kwargs

        return umap.UMAP(
            **umap_stability_kwargs(),
            n_components=dims,
            n_neighbors=int(min(15, n - 1)),
            min_dist=0.0,  # pack dense regions tightly: good for density-based clustering
            n_jobs=1,
            metric="cosine",
            random_state=seed,
        ).fit_transform(matrix)
    return matrix  # unit vectors: euclidean distance is a monotone function of cosine distance


# With few distinct answers (short-answer questions where most people typed the same thing) density
# estimation has too little to work with: HDBSCAN put "başdadı" and "başdadır" (0.91 cosine) in different
# clusters. Below this size, answers are grouped by a plain similarity threshold instead.
SMALL_DISTINCT = 100
SMALL_SIMILARITY = 0.75


def _cluster_small(matrix: np.ndarray, used: dict[str, Any]) -> ClusterResult:
    """Average-linkage grouping of distinct answers: a group's members are on average at least
    SMALL_SIMILARITY cosine-similar. A group holding a single answer (counting duplicates) is noise (-1)."""
    from sklearn.cluster import AgglomerativeClustering

    unique, inverse, counts = np.unique(np.round(matrix, 6), axis=0, return_inverse=True, return_counts=True)
    inverse = np.asarray(inverse).reshape(-1)
    if unique.shape[0] < 2:
        labels_u = np.zeros(unique.shape[0], dtype=int)
    else:
        labels_u = AgglomerativeClustering(
            n_clusters=None, distance_threshold=1 - SMALL_SIMILARITY, linkage="average", metric="cosine"
        ).fit_predict(unique)
    sizes = np.bincount(labels_u, weights=counts)
    keep = sorted((c for c in range(len(sizes)) if sizes[c] >= 2), key=lambda c: -sizes[c])
    remap = {c: i for i, c in enumerate(keep)}  # largest group first, like HDBSCAN's numbering intent
    labels = np.array([remap.get(int(labels_u[k]), -1) for k in inverse], dtype=int)
    used["note"] = f"only {unique.shape[0]} distinct answers; grouped by similarity >= {SMALL_SIMILARITY} instead of HDBSCAN"
    used["algorithm_used"] = "similarity-threshold"
    return ClusterResult(labels, (labels >= 0).astype(float), used)


def cluster(matrix: np.ndarray, algorithm: str, params: dict[str, Any], seed: int) -> ClusterResult:
    n = matrix.shape[0]
    used = dict(params)
    if n < 3:
        return ClusterResult(np.full(n, -1), np.zeros(n), used)
    if algorithm == "hdbscan" and np.unique(np.round(matrix, 6), axis=0).shape[0] < SMALL_DISTINCT:
        return _cluster_small(matrix, used)
    features = _feature_space(matrix, params, seed)

    if algorithm == "hdbscan":
        from sklearn.cluster import HDBSCAN

        requested = params["min_cluster_size"]
        # "auto": about 2.5% of the answers, at least 10. Smaller values split one idea into many paraphrase-level
        # clusters; larger ones merge different ideas.
        size = max(10, n // 40) if requested == "auto" else int(requested)
        min_cluster_size = int(max(2, min(size, n // 2)))
        min_samples = int(max(1, min(params["min_samples"], min_cluster_size)))
        used.update(min_cluster_size=min_cluster_size, min_samples=min_samples)
        model = HDBSCAN(min_cluster_size=min_cluster_size, min_samples=min_samples, copy=True).fit(features)
        return ClusterResult(model.labels_.astype(int), model.probabilities_.astype(float), used)

    k = int(max(1, min(params["n_clusters"], n)))
    used["n_clusters"] = k
    if algorithm == "kmeans":
        from sklearn.cluster import KMeans

        labels = KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(features)
    else:
        from sklearn.cluster import AgglomerativeClustering

        labels = AgglomerativeClustering(n_clusters=k, linkage=params["linkage"], metric="cosine").fit_predict(features)
    return ClusterResult(labels.astype(int), np.ones(n), used)


_STOP = set(
    ["a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "with", "by", "from", "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those", "as", "if", "then", "than", "so", "such", "not", "no", "do", "does", "did", "can", "could", "will", "would", "should", "may", "might", "must", "i", "you", "he", "she", "we", "they", "them", "their", "our", "your", "my", "me", "his", "her", "him", "us", "also", "very", "more", "most", "much", "many", "some", "any", "all", "because", "which", "who", "what", "when", "where", "how", "there", "here", "into", "about", "over", "under", "out", "up", "down", "just", "only", "other", "same", "own", "too", "s", "t", "je", "se", "na", "a", "v", "z", "ze", "to", "že", "do", "pro", "jako", "ale", "nebo", "by", "být", "jsou", "ve", "tak", "od", "po"]
)


def cluster_keywords(texts: list[str], labels: np.ndarray, top_n: int = 5) -> dict[int, list[str]]:
    """Distinctive terms per cluster using class-based TF-IDF (each cluster treated as one document)."""
    from sklearn.feature_extraction.text import CountVectorizer

    clusters = sorted({int(c) for c in labels if c >= 0})
    if not clusters:
        return {}
    docs = [" ".join(texts[i] for i in np.where(labels == c)[0]) for c in clusters]
    try:
        vectorizer = CountVectorizer(stop_words=list(_STOP), token_pattern=r"(?u)\b[^\W\d_]{3,}\b", lowercase=True)
        counts = vectorizer.fit_transform(docs).toarray().astype(float)
    except ValueError:
        return {c: [] for c in clusters}
    terms = vectorizer.get_feature_names_out()
    tf = counts / np.maximum(counts.sum(axis=1, keepdims=True), 1)
    avg_words = counts.sum() / len(clusters)
    idf = np.log(1 + avg_words / np.maximum(counts.sum(axis=0), 1))
    scores = tf * idf
    return {c: [terms[j] for j in np.argsort(-scores[i])[:top_n] if scores[i, j] > 0] for i, c in enumerate(clusters)}


def representatives(matrix: np.ndarray, labels: np.ndarray, top_n: int = 3) -> dict[int, list[int]]:
    """Row indices of the answers closest to each cluster's centroid in embedding space."""
    reps: dict[int, list[int]] = {}
    for c in sorted({int(c) for c in labels if c >= 0}):
        rows = np.where(labels == c)[0]
        centroid = matrix[rows].mean(axis=0)
        centroid /= np.linalg.norm(centroid) or 1
        order = np.argsort(-(matrix[rows] @ centroid))
        reps[c] = rows[order[:top_n]].tolist()
    return reps
