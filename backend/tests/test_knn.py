import numpy as np
import pytest

from app.services.evaluation import knn


def _blobs(seed=0):
    rng = np.random.default_rng(seed)
    a = rng.normal(0, 0.05, (20, 16)) + np.eye(16)[0]
    b = rng.normal(0, 0.05, (20, 16)) + np.eye(16)[1]
    m = np.vstack([a, b])
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def test_predicts_label_of_its_neighbourhood():
    m = _blobs()
    refs = np.array([0, 1, 2, 3, 4, 20, 21, 22, 23, 24])
    labels = np.array(["OK"] * 5 + ["BAD"] * 5)
    params = knn.resolve_params({"k": 5, "min_examples": 2})
    preds = knn.predict(m, np.arange(40), refs, labels, params)
    assert all(p.label == "OK" for p in preds[5:20])
    assert all(p.label == "BAD" for p in preds[25:40])
    assert all(p.confidence > 0.8 for p in preds[5:20])


def test_leave_one_out_never_votes_for_itself():
    m = _blobs()
    refs = np.array([0, 1, 2])
    labels = np.array(["OK", "OK", "OK"])
    params = knn.resolve_params({"k": 3, "min_examples": 1})
    pred = knn.predict(m, np.array([0]), refs, labels, params)[0]
    assert all(row != 0 for row, _, _ in pred.neighbours)
    assert len(pred.neighbours) == 2


def test_smoothed_confidence_is_never_certain_with_one_neighbour():
    m = _blobs()
    params = knn.resolve_params({"k": 1, "min_examples": 1, "similarity_threshold": 0.0})
    pred = knn.predict(m, np.array([1]), np.array([0]), np.array(["OK"]), params)[0]
    s = pred.neighbours[0][1]
    assert pred.confidence == pytest.approx((s + 0.5) / (s + 1), abs=1e-3)
    assert pred.confidence < 1


def test_similarity_threshold_and_min_examples():
    m = _blobs()
    refs = np.array([0, 1, 2, 3, 4])
    labels = np.array(["OK"] * 5)
    strict = knn.resolve_params({"k": 5, "similarity_threshold": 0.99, "min_examples": 1})
    far = knn.predict(m, np.array([30]), refs, labels, strict)[0]
    assert far.label is None and far.reason == "no_similar_reference"
    too_few = knn.resolve_params({"min_examples": 10})
    assert knn.predict(m, np.array([30]), refs, labels, too_few)[0].reason == "insufficient_references"


def test_conflicting_neighbourhood_is_uncertain():
    m = _blobs()
    refs = np.array([0, 1, 2, 3])
    labels = np.array(["OK", "BAD", "OK", "BAD"])
    params = knn.resolve_params({"k": 4, "min_examples": 1})
    pred = knn.predict(m, np.array([10]), refs, labels, params)[0]
    assert pred.conflicting and pred.label is None and pred.reason == "conflicting"


def test_rejects_bad_parameters():
    with pytest.raises(ValueError):
        knn.resolve_params({"k": 0})
    with pytest.raises(ValueError):
        knn.resolve_params({"unknown": 1})
