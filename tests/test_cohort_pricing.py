import tempfile
import unittest
from pathlib import Path

from app import create_app
from domain import Store


class CohortPricingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.client = create_app(self.path, codex_enabled=False).test_client()

    def preview(self, segment, lines, **changes):
        result = self.client.post("/api/quote/preview", json={
            "project": "east", "segment": segment, "lines": lines,
            "budget": 200000, "deadline": 30, **changes,
        })
        self.assertEqual(200, result.status_code, result.get_data(as_text=True))
        return result.get_json()

    def test_same_sku_and_price_route_differently_for_two_customer_groups(self):
        entries = [{"code": "SV-G210", "quantity": 2, "unit_price": 46000,
                    "list_price": 1, "average_price": 1, "total": 1}]
        government = self.preview("政企", entries)["lines"][0]
        channel = self.preview("渠道", entries)["lines"][0]
        self.assertEqual((46800, 46332, 92000, 3), (
            government["list_price"], government["average_price"], government["total"],
            government["average_sample_count"],
        ))
        self.assertEqual("commercial_director", government["role"])
        self.assertEqual(44928, channel["average_price"])
        self.assertEqual("sales_manager", channel["role"])

    def test_strict_price_boundary_and_duplicate_lines(self):
        entries = [
            {"code": "SV-G210", "quantity": 1, "unit_price": 46332},
            {"code": "SV-G210", "quantity": 1, "unit_price": 46331.99},
            {"code": "SV-G210", "quantity": 2, "unit_price": 46332},
        ]
        rows = self.preview("政企", entries)["lines"]
        self.assertEqual([46332, 46331.99, 92664], [row["total"] for row in rows])
        self.assertEqual(["sales_manager", "commercial_director", "sales_manager"], [row["role"] for row in rows])
        self.assertEqual([3, 3, 3], [row["logistics_days"] for row in rows])

    def test_average_uses_arithmetic_mean_and_missing_history_is_flagged(self):
        store = Store(self.path / "business.sqlite3")
        with store.connect() as db:
            db.execute("INSERT INTO price_history VALUES(?,?,?,?)", ("SV-G210", "政企", "2026-12-10", 47000))
            db.execute("DELETE FROM price_history WHERE code=? AND segment=?", ("SV-G210", "互联网"))
        entries = [{"code": "SV-G210", "quantity": 4}]
        result = self.preview("政企", entries)["lines"][0]
        self.assertEqual(46499, result["average_price"])
        self.assertEqual(4, result["average_sample_count"])
        self.assertEqual(46800, result["unit_price"])
        self.assertGreater(result["production_days"], 0)
        missing = self.preview("互联网", entries)["lines"][0]
        self.assertIsNone(missing["average_price"])
        self.assertEqual(0, missing["average_sample_count"])
        self.assertEqual("commercial_director", missing["role"])
