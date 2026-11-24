from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("statsmodels")
pytest.importorskip("xgboost")
import numpy as np

PROJECT = Path(__file__).resolve().parents[1] / "data" / "manufacturing_synthetic"


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(PROJECT))
    monkeypatch.syspath_prepend(str(PROJECT / "evaluation"))
    from forecasting import load_panel
    from models import DirectDesign, univariate
    from replenishment import inventory_decision, run_trials, visible_leads

    return load_panel, DirectDesign, univariate, inventory_decision, run_trials, visible_leads


def test_direct_design_withholds_holdout_labels_and_inputs(modules):
    _, design, uni, *_ = modules
    sample = np.array([[5 + n % 7 for n in range(100)], [8 + n % 9 for n in range(100)]], dtype=float)
    different_future = sample.copy()
    different_future[:, 78:] += 1000
    a = design(sample, date(2024, 11, 18), ["Nos", "Kg"])
    b = design(different_future, date(2024, 11, 18), ["Nos", "Kg"])
    for lead in range(4):
        one, two = a.fit_arrays(78, lead), b.fit_arrays(78, lead)
        assert all(np.array_equal(x, y) for x, y in zip(one, two, strict=True))
        assert one[1].shape[1] == 78 - 12 - lead
    for pooled in (False, True):
        assert np.array_equal(a.predict(78, pooled=pooled), b.predict(78, pooled=pooled))
    for model in ("Last observation", "Moving Average", "ETS"):
        assert np.array_equal(uni(model, sample[:, :78], 4), uni(model, different_future[:, :78], 4))


def test_planned_replenishment_uses_visible_leads_and_reorder_threshold(modules):
    _, _, _, decision, _, leads = modules
    observed = [("A", "2026-05-17", 7), ("A", "2026-05-18", 30), ("B", "2026-05-10", 50)]
    assert leads(observed, "A", "2026-05-18") == [7]
    assert leads(observed, "A", "2026-05-19") == [7, 30]
    assert decision([10] * 26, [10, 12, 14, 16], 2, 20)[:3] == (16, 22, 36)
    assert decision([10] * 26, [10, 12, 14, 16], 2, 23)[0] == 0


def test_supply_trials_conserve_stock_and_current_demand_cannot_change_current_order(modules, monkeypatch):
    load, _, _, _, trials, _ = modules
    import replenishment

    monkeypatch.setattr(replenishment, "REPLICATES", 1)
    start = date(2024, 11, 18)
    dataset = PROJECT / "v1"
    raw = load(dataset, "raw_consumption", start, 104)
    finished = load(dataset, "finished_demand", start, 104)
    predictions = {t: np.repeat(finished.values[:, t-1:t], 4, axis=1) for t in range(78, 104)}
    result = trials(dataset, raw, finished, predictions, 78)
    assert len(result) == 2 * 26 * 30
    for row in result:
        assert row["ending_stock_qty"] == pytest.approx(row["on_hand_before_new_demand"] - row["filled_new_qty"])
        assert row["demand_qty"] == pytest.approx(row["filled_new_qty"] + row["unmet_new_qty"])
        assert row["ending_pending_qty"] == pytest.approx(row["pending_before_order"] + row["ordered_qty"])
        assert row["ending_backlog_qty"] == pytest.approx(row["backlog_before_demand"] + row["unmet_new_qty"])
    raw.values[:, 78:] *= 10
    altered = trials(dataset, raw, finished, predictions, 78)
    original_orders = [(r["policy"], r["sku"], r["ordered_qty"]) for r in result if r["week_start"] == "2026-05-18"]
    new_orders = [(r["policy"], r["sku"], r["ordered_qty"]) for r in altered if r["week_start"] == "2026-05-18"]
    assert original_orders == new_orders
