import pytest

from app.services.evaluation.metrics import binary_report, calibration, cohens_kappa, fleiss_kappa


def test_binary_report_denominators():
    y_true = ["OK", "OK", "OK", "BAD", "BAD", "BAD"]
    y_pred = ["OK", "OK", "BAD", "BAD", None, "OK"]
    r = binary_report(y_true, y_pred)
    assert r["evaluated"] == 6
    assert r["covered"] == 5 and r["uncertain"] == 1
    assert r["coverage"] == pytest.approx(5 / 6, abs=1e-4)
    assert r["confusion"] == {"tp": 2, "tn": 1, "fp": 1, "fn": 1, "positive": "OK"}
    assert r["accuracy"] == pytest.approx(3 / 5, abs=1e-4)
    assert r["accuracy_all"] == pytest.approx(3 / 6, abs=1e-4)
    assert r["per_class"]["OK"]["precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert r["per_class"]["OK"]["recall"] == pytest.approx(2 / 3, abs=1e-4)
    assert r["per_class"]["BAD"]["precision"] == pytest.approx(1 / 2, abs=1e-4)


def test_binary_report_handles_no_predictions():
    r = binary_report(["OK", "BAD"], [None, None])
    assert r["covered"] == 0 and r["accuracy"] is None and r["coverage"] == 0


def test_cohens_kappa_known_value():
    # Classic example: 50 items, raters agree on 20 yes + 15 no. po = 0.7, pe = 0.5 -> kappa = 0.4
    a = ["Y"] * 25 + ["N"] * 25
    b = ["Y"] * 20 + ["N"] * 5 + ["Y"] * 10 + ["N"] * 15
    assert cohens_kappa(a, b) == pytest.approx(0.4, abs=1e-4)
    assert cohens_kappa(["OK", "BAD"], ["OK", "BAD"]) == 1.0


def test_fleiss_kappa_wikipedia_example():
    # Fleiss (1971) worked example as given on Wikipedia: kappa = 0.210
    rows = [
        [0, 0, 0, 0, 14], [0, 2, 6, 4, 2], [0, 0, 3, 5, 6], [0, 3, 9, 2, 0], [2, 2, 8, 1, 1],
        [7, 7, 0, 0, 0], [3, 2, 6, 3, 0], [2, 5, 3, 2, 2], [6, 5, 2, 1, 0], [0, 2, 2, 3, 7],
    ]
    counts = [{j: v for j, v in enumerate(r) if v} for r in rows]
    assert fleiss_kappa(counts)["kappa"] == pytest.approx(0.210, abs=1e-3)


def test_fleiss_ignores_single_rated_items():
    assert fleiss_kappa([{"OK": 1}])["items"] == 0


def test_calibration_bins_cover_range():
    bins = calibration([0.55, 0.95, 1.0], [True, False, True], bins=5)
    assert sum(b["count"] for b in bins) == 3
    assert bins[-1]["count"] == 2


def test_list_settings_accept_comma_separated_env(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("LANTERN_CORS_ORIGINS", "http://a, http://b")
    monkeypatch.setenv("LANTERN_EMBEDDING_API_MODELS", '["nomic-embed-text"]')
    s = Settings()
    assert s.cors_origins == ["http://a", "http://b"] and s.embedding_api_models == ["nomic-embed-text"]
