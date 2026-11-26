# -*- coding: utf-8 -*-
"""
DIGNANTI V18 — تست‌های فاز ۱۸ (تکمیلِ بخشِ ۷): زیرساخت‌هایِ تازه + پاداشِ صنعتی
================================================================
اجرا (از ریشه‌ی پروژه - پوشه‌ی mrx):
    python3 -m unittest tests.test_economy_infrastructure_phase18 -v
"""
from __future__ import annotations

import os
import sys
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(TESTS_DIR)
TELEGRAM_STUB_DIR = os.path.join(TESTS_DIR, "_telegram_stub")

sys.path.insert(0, TELEGRAM_STUB_DIR)
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, TESTS_DIR)

import _stub_bot  # noqa: E402
sys.modules["bot"] = _stub_bot

import config  # noqa: E402
import economy_infrastructure  # noqa: E402
import economy_business  # noqa: E402

CHAT = 19019
UID = 1

NEW_TYPES = [
    "electric_grid", "university", "commercial_center", "industrial_zone",
    "residential_zone", "tourism_zone", "logistics_center",
]


def _reset_all():
    economy_infrastructure._infra.clear()
    economy_business._businesses.clear()
    economy_business._next_id.clear()


def _make_business(chat_id, uid, btype="factory", inventory=500):
    b = {
        "id": economy_business._new_id(chat_id, uid), "type": btype, "level": 1,
        "employees": 0, "inventory": inventory, "price_mult": 1.0, "ad_until": None,
        "last_collect_ts": time.time(), "last_tax_ts": time.time(), "purchased_ts": time.time(),
        "lifetime_revenue": 0, "lifetime_expense": 0, "history": [],
        "debt": 0, "crisis_strikes": 0, "bankrupt": False, "partners": {},
        "branches": 1, "employed_users": {}, "account_balance": 0, "profit_routing": "wallet",
    }
    economy_business.owned(chat_id, uid).append(b)
    return b


class NewInfrastructureTypesTest(unittest.TestCase):
    def test_all_new_types_exist_with_full_schema(self):
        required = {"name", "base_cost", "cost_growth", "quality_weight"}
        for key in NEW_TYPES:
            self.assertIn(key, config.INFRASTRUCTURE_TYPES)
            info = config.INFRASTRUCTURE_TYPES[key]
            self.assertEqual(required - set(info.keys()), set())

    def test_existing_types_untouched(self):
        for key in ("power_plant", "roads", "hospital", "school", "water_system"):
            self.assertIn(key, config.INFRASTRUCTURE_TYPES)

    def test_new_types_appear_in_list_all(self):
        _reset_all()
        rows = economy_infrastructure.list_all(CHAT)
        keys = {r["key"] for r in rows}
        for key in NEW_TYPES:
            self.assertIn(key, keys)

    def test_aliases_resolve_to_correct_keys(self):
        self.assertEqual(economy_infrastructure._resolve_type("دانشگاه"), "university")
        self.assertEqual(economy_infrastructure._resolve_type("مرکز لجستیک"), "logistics_center")
        self.assertEqual(economy_infrastructure._resolve_type("منطقه‌ی صنعتی"), "industrial_zone")

    def test_new_types_contribute_to_quality_index(self):
        _reset_all()
        before = economy_infrastructure.quality_index(CHAT)
        economy_infrastructure._entry(CHAT, "university")["level"] = 10
        after = economy_infrastructure.quality_index(CHAT)
        self.assertGreater(after, before)


class IndustrialBonusTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def test_no_industrial_zone_gives_neutral_multiplier(self):
        self.assertEqual(economy_infrastructure.industrial_bonus_multiplier(CHAT), 1.0)

    def test_industrial_zone_level_raises_multiplier(self):
        economy_infrastructure._entry(CHAT, "industrial_zone")["level"] = 5
        mult = economy_infrastructure.industrial_bonus_multiplier(CHAT)
        expected = 1.0 + 5 * config.INFRASTRUCTURE_INDUSTRIAL_BONUS_PER_LEVEL
        self.assertAlmostEqual(mult, expected, places=4)

    def test_bonus_boosts_factory_revenue(self):
        b = _make_business(CHAT, UID, btype="factory")
        base_revenue = economy_business.hourly_revenue(CHAT, b)
        economy_infrastructure._entry(CHAT, "industrial_zone")["level"] = 5
        boosted_revenue = economy_business.hourly_revenue(CHAT, b)
        self.assertGreater(boosted_revenue, base_revenue)

    def test_bonus_does_not_affect_unrelated_business(self):
        b = _make_business(CHAT, UID, btype="shop")
        base_revenue = economy_business.hourly_revenue(CHAT, b)
        economy_infrastructure._entry(CHAT, "industrial_zone")["level"] = 5
        after_revenue = economy_business.hourly_revenue(CHAT, b)
        self.assertAlmostEqual(base_revenue, after_revenue, places=4)

    def test_zero_level_means_zero_behavior_change(self):
        b = _make_business(CHAT, UID, btype="manufacturing_co")
        revenue1 = economy_business.hourly_revenue(CHAT, b)
        revenue2 = economy_business.hourly_revenue(CHAT, b)
        self.assertEqual(revenue1, revenue2)
        self.assertEqual(economy_infrastructure.industrial_bonus_multiplier(CHAT), 1.0)


if __name__ == "__main__":
    unittest.main()
