import numpy as np
import pytest

from app.services.clustering.algorithms import cluster, cluster_keywords, representatives
from app.services.embeddings.encoders import HashingEncoder
from app.services.projections.reducers import projection_quality, reduce_to_2d, resolve_parameters


def _data(n_per=40, dims=32, seed=1):
    rng = np.random.default_rng(seed)
    centres = np.eye(dims)[:3] * 3
    m = np.vstack([c + rng.normal(0, 0.3, (n_per, dims)) for c in centres])
    return m / np.linalg.norm(m, axis=1, keepdims=True)


@pytest.mark.parametrize("algorithm", ["pca", "umap", "tsne"])
def test_projection_is_reproducible_with_a_fixed_seed(algorithm):
    m = _data()
    params = resolve_parameters(algorithm, {"max_iter": 300} if algorithm == "tsne" else None)
    a, _ = reduce_to_2d(m, algorithm, params, seed=7)
    b, _ = reduce_to_2d(m, algorithm, params, seed=7)
    assert a.shape == (120, 2)
    np.testing.assert_allclose(a, b)
    assert np.abs(a).max() == pytest.approx(1.0)


def test_umap_different_seed_gives_different_layout():
    m = _data()
    params = resolve_parameters("umap", None)
    a, _ = reduce_to_2d(m, "umap", params, seed=1)
    b, _ = reduce_to_2d(m, "umap", params, seed=2)
    assert not np.allclose(a, b)


def test_small_inputs_are_handled():
    m = _data()[:4]
    coords, used = reduce_to_2d(m, "umap", resolve_parameters("umap", None), seed=0)
    assert coords.shape == (4, 2) and "note" in used
    assert reduce_to_2d(m[:1], "tsne", resolve_parameters("tsne", None), 0)[0].shape == (1, 2)


def test_projection_quality_is_high_for_separated_clusters():
    m = _data()
    coords, _ = reduce_to_2d(m, "umap", resolve_parameters("umap", None), seed=3)
    q = projection_quality(m, coords, seed=3)
    assert 0.8 < q["trustworthiness"] <= 1.0
    assert 0 < q["knn_preservation"] <= 1.0


@pytest.mark.parametrize("algorithm,params", [("hdbscan", {"min_cluster_size": 10, "min_samples": 5, "space": "umap", "umap_dimensions": 10}),
                                              ("kmeans", {"n_clusters": 3, "space": "embedding"})])
def test_clustering_recovers_blobs(algorithm, params):
    m = _data()
    result = cluster(m, algorithm, params, seed=0)
    found = {int(c) for c in result.labels if c >= 0}
    assert len(found) == 3
    for block in range(3):
        labels = result.labels[block * 40 : (block + 1) * 40]
        labels = labels[labels >= 0]
        assert len(set(labels.tolist())) == 1  # each blob ends up in one cluster


def test_keywords_and_representatives():
    texts = ["fossil fuels carbon"] * 3 + ["ozone hole heat"] * 3
    labels = np.array([0, 0, 0, 1, 1, 1])
    kw = cluster_keywords(texts, labels)
    assert "fossil" in kw[0] and "ozone" in kw[1]
    m = _data(n_per=3)[:6]
    reps = representatives(m, labels, top_n=2)
    assert set(reps) == {0, 1} and len(reps[0]) == 2


def test_hashing_encoder_is_deterministic_and_normalised():
    enc = HashingEncoder()
    a = enc.encode(["burning fossil fuels", "burning fossil fuels releases CO2", "I like pizza"])
    b = enc.encode(["burning fossil fuels"])
    np.testing.assert_allclose(a[0], b[0])
    np.testing.assert_allclose(np.linalg.norm(a, axis=1), 1.0, rtol=1e-5)
    assert a[0] @ a[1] > a[0] @ a[2]


@pytest.mark.model
def test_sentence_transformer_produces_384_dimensional_semantic_vectors():
    from app.services.embeddings.encoders import SentenceTransformerEncoder

    enc = SentenceTransformerEncoder("sentence-transformers/all-MiniLM-L6-v2")
    v = enc.encode(["Greenhouse gases trap heat.", "CO2 traps heat in the atmosphere.", "I like pizza."])
    assert v.shape == (3, 384) and enc.dimensions == 384
    assert v[0] @ v[1] > v[0] @ v[2] + 0.2
