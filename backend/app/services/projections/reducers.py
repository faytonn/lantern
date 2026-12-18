"""Dimensionality reduction to 2D. Pure functions over numpy arrays, deterministic for a fixed seed."""

from __future__ import annotations

import os
from typing import Any

import numpy as np

ALGORITHMS = ("umap", "pca", "tsne")

DEFAULT_PARAMETERS: dict[str, dict[str, Any]] = {
    "umap": {"n_neighbors": 15, "min_dist": 0.1, "metric": "cosine"},
    "pca": {"whiten": False},
    "tsne": {"perplexity": 30.0, "learning_rate": "auto", "max_iter": 1000, "metric": "cosine"},
}


def resolve_parameters(algorithm: str, overrides: dict[str, Any] | None) -> dict[str, Any]:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"Unknown projection algorithm '{algorithm}'")
    params = dict(DEFAULT_PARAMETERS[algorithm])
    allowed = set(params)
    for key, value in (overrides or {}).items():
        if key not in allowed:
            raise ValueError(f"Parameter '{key}' is not supported by {algorithm}")
        params[key] = value
    return params


def umap_stability_kwargs() -> dict[str, Any]:
    """umap-learn 0.6 announced a change of its default layout pipeline. Pin the current one explicitly so a
    library upgrade cannot silently change projections computed with the same seed and parameters."""
    import inspect

    import umap

    return {"compatibility_layout": True} if "compatibility_layout" in inspect.signature(umap.UMAP).parameters else {}


# Below this many distinct answers UMAP has too few neighbours to learn a shape: it breaks near-identical
# answers into separate islands and pushes them to the edges. PCA keeps real distances instead.
UMAP_MIN_POINTS = 100

# PCA coordinates are in cosine-space units (unit vectors). A spread smaller than this is not magnified to
# fill the plot, so a set of near-identical answers stays one compact group in the middle.
PCA_MIN_SCALE = 0.35


def _normalise_coordinates(coords: np.ndarray, min_scale: float = 0.0) -> np.ndarray:
    """Centre on the origin and scale so the largest absolute coordinate is 1 (or less, when the spread is
    below min_scale). Shape is preserved."""
    coords = coords - coords.mean(axis=0, keepdims=True)
    scale = max(float(np.abs(coords).max()), min_scale) or 1.0
    return (coords / scale).astype(np.float64)


def reduce_to_2d(matrix: np.ndarray, algorithm: str, params: dict[str, Any], seed: int) -> tuple[np.ndarray, dict]:
    """Return (n, 2) coordinates and the parameters actually used (small inputs clamp some of them).

    Identical vectors (the same answer typed by several people) are reduced once and share a position.
    Many exact duplicates make UMAP and t-SNE see distance-0 neighbourhoods and split the data into
    disconnected islands."""
    used = dict(params)
    if matrix.shape[0] == 0:
        return np.zeros((0, 2)), used
    unique, inverse = np.unique(np.round(matrix, 6), axis=0, return_inverse=True)
    inverse = np.asarray(inverse).reshape(-1)
    used["distinct_points"] = int(unique.shape[0])
    coords = _reduce_unique(unique, algorithm, params, seed, used)
    return coords[inverse], used


def _reduce_unique(matrix: np.ndarray, algorithm: str, params: dict[str, Any], seed: int, used: dict) -> np.ndarray:
    n = matrix.shape[0]
    if n < 3:
        coords = np.zeros((n, 2))
        coords[:, 0] = np.linspace(-0.5, 0.5, n) if n > 1 else 0
        used["note"] = "fewer than 3 distinct points; placed on a line"
        return coords

    min_scale = 0.0
    if algorithm == "umap" and n < UMAP_MIN_POINTS:
        algorithm = "pca"
        used["algorithm_used"] = "pca"
        used["note"] = f"only {n} distinct answers (UMAP needs {UMAP_MIN_POINTS}+); PCA used instead"
    if algorithm == "pca":
        from sklearn.decomposition import PCA

        whiten = bool(params.get("whiten"))
        coords = PCA(n_components=2, whiten=whiten, random_state=seed).fit_transform(matrix)
        min_scale = 0.0 if whiten else PCA_MIN_SCALE
    elif algorithm == "tsne":
        from sklearn.manifold import TSNE

        perplexity = float(min(params["perplexity"], max(1.0, (n - 1) / 3)))
        used["perplexity"] = perplexity
        coords = TSNE(
            n_components=2,
            perplexity=perplexity,
            learning_rate=params["learning_rate"],
            max_iter=int(params["max_iter"]),
            metric=params["metric"],
            init="pca",
            random_state=seed,
        ).fit_transform(matrix)
    elif algorithm == "umap":
        os.environ.setdefault("NUMBA_CACHE_DIR", "/tmp/numba-cache")
        import umap

        n_neighbors = int(min(params["n_neighbors"], n - 1))
        used["n_neighbors"] = n_neighbors
        # random_state makes UMAP deterministic (it also disables its parallel optimisation).
        reducer = umap.UMAP(
            **umap_stability_kwargs(),
            n_components=2,
            n_neighbors=n_neighbors,
            min_dist=float(params["min_dist"]),
            metric=params["metric"],
            random_state=seed,
            n_jobs=1,  # a fixed random_state forces single-threaded optimisation anyway
            init="spectral" if n > n_neighbors + 2 else "random",
        )
        coords = reducer.fit_transform(matrix)
    else:
        raise ValueError(f"Unknown projection algorithm '{algorithm}'")
    return _normalise_coordinates(np.asarray(coords), min_scale)


def projection_quality(matrix: np.ndarray, coords: np.ndarray, seed: int, k: int = 10, sample: int = 2000) -> dict:
    """How faithfully the 2D layout keeps high-dimensional neighbourhoods.

    - trustworthiness (sklearn): 1.0 means no point has 2D neighbours that are far away in the original space.
    - knn_preservation: average share of each point's k nearest cosine neighbours that are also among its
      k nearest 2D neighbours.
    Computed on a seeded random sample of at most `sample` points.
    """
    from sklearn.manifold import trustworthiness
    from sklearn.neighbors import NearestNeighbors

    n = matrix.shape[0]
    k = min(k, n // 2 - 1)  # trustworthiness needs k < n / 2
    if k < 2:
        return {"k": k, "sample_size": n, "trustworthiness": None, "knn_preservation": None}
    rng = np.random.default_rng(seed)
    idx = np.sort(rng.choice(n, size=min(n, sample), replace=False))
    high, low = matrix[idx], coords[idx]
    trust = float(trustworthiness(high, low, n_neighbors=k, metric="cosine"))
    nn_high = NearestNeighbors(n_neighbors=k + 1, metric="cosine").fit(high).kneighbors(return_distance=False)
    nn_low = NearestNeighbors(n_neighbors=k + 1).fit(low).kneighbors(return_distance=False)
    overlap = np.mean([len(set(a[:k]) & set(b[:k])) / k for a, b in zip(nn_high, nn_low, strict=True)])
    return {
        "k": k,
        "sample_size": int(len(idx)),
        "trustworthiness": round(trust, 4),
        "knn_preservation": round(float(overlap), 4),
    }
