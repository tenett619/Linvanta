from datetime import date, datetime
import unittest

import numpy as np

from benchmark import mase_scale, metrics
from models import MIN_FEATURE_WEEKS, forecast, supervised
from preprocess import CONFIG, evaluate_row


class PreprocessingTests(unittest.TestCase):
    def test_sales_filters(self):
        row = [1001, 12345.0, 'Item', 3, datetime(2010, 1, 2), 2.5, '', 'United Kingdom']
        dates = (date(2009, 12, 7), date(2011, 12, 5))
        self.assertEqual(evaluate_row(row, *dates), ('retained', ('12345', 3, 3)))
        cases = [(0, 'C1001', 'cancelled_invoice'), (1, 'POST', 'nonstandard_stock_code'),
                 (3, -3, 'nonpositive_or_invalid_quantity'), (3, float('nan'), 'nonpositive_or_invalid_quantity'),
                 (5, 0, 'nonpositive_or_invalid_price'), (7, 'France', 'other_country'),
                 (4, datetime(2011, 12, 5), 'outside_complete_weeks')]
        for index, value, reason in cases:
            with self.subTest(reason=reason):
                candidate = row.copy()
                candidate[index] = value
                self.assertEqual(evaluate_row(candidate, *dates), (reason, None))


class MetricsTests(unittest.TestCase):
    def test_pooled_denominators_and_signed_bias(self):
        rows = [dict(actual_units=10, error_units=-4, mase_scale=2),
                dict(actual_units=30, error_units=8, mase_scale=None)]
        result = metrics(rows)
        self.assertEqual(result['wape_pct'], 30)
        self.assertEqual(result['bias_pct'], 10)
        self.assertEqual(result['mase'], 2)
        self.assertEqual(result['mase_observations'], 1)

    def test_four_week_mase_scale_ignores_unaligned_prefix(self):
        self.assertEqual(mase_scale(np.array([99, 1, 1, 1, 1, 3, 3, 3, 3]), 4), 8)
        self.assertIsNone(mase_scale(np.ones(12), 4))
        self.assertIsNone(mase_scale(np.ones(3), 4))
        self.assertIsNone(metrics([dict(actual_units=0, error_units=2, mase_scale=None)])['wape_pct'])


class LeakageTests(unittest.TestCase):
    def setUp(self):
        self.data = np.arange(164, dtype=float).reshape(2, 82) % 11
        self.origin = 75
        self.future_changed = self.data.copy()
        self.future_changed[:, self.origin:] = 100000

    def test_supervised_labels_end_at_or_before_the_origin(self):
        x, y, end = supervised(self.data, self.origin, 4)
        new_x, new_y, _ = supervised(self.future_changed, self.origin, 4)
        self.assertEqual(end, self.origin)
        self.assertEqual(len(y), 2 * (self.origin - 4 - MIN_FEATURE_WEEKS + 1))
        self.assertEqual(y[-1], np.sum(self.data[-1, self.origin-4:self.origin]))
        np.testing.assert_array_equal(new_x, x)
        np.testing.assert_array_equal(new_y, y)

    def test_all_four_model_forecasts_ignore_future_actuals(self):
        original, _ = forecast(self.data, self.origin, CONFIG)
        changed, _ = forecast(self.future_changed, self.origin, CONFIG)
        self.assertEqual(len(original), 4)
        for name in original:
            with self.subTest(model=name):
                np.testing.assert_array_equal(original[name], changed[name])
        np.testing.assert_array_equal(original['Seasonal Naive'], self.data[:, 23:27].sum(axis=1))
        np.testing.assert_array_equal(original['Moving Average'], self.data[:, 67:75].mean(axis=1)*4)


if __name__ == '__main__':
    unittest.main()
