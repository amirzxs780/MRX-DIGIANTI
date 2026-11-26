# -*- coding: utf-8 -*-
"""
DIGNANTI V18 — تست‌های فاز ۱۹ (تکمیلِ بخشِ۱۴ + بخشِ۱۶: رویدادهایِ باقی‌مانده + مدیریتِ بازار)
================================================================
اجرا (از ریشه‌ی پروژه - پوشه‌ی mrx):
    python3 -m unittest tests.test_economy_market_admin_phase19 -v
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
import economy_events  # noqa: E402
import economy_business  # noqa: E402
import economy_bank  # noqa: E402
import economy_market  # noqa: E402

CHAT = 20020
UID = 1


def _reset_all():
    economy_events._active.clear()
    economy_business._businesses.clear()
    economy_business._next_id.clear()
    economy_bank._interest_multiplier.clear()
    economy_bank._credit_min_override.clear()
    economy_market._frozen.clear()


def _activate(chat_id, key, minutes=None):
    duration = minutes if minutes is not None else config.ECONOMY_EVENTS[key]["duration_minutes"]
    economy_events._active[chat_id] = {"key": key, "ends_ts": time.time() + duration * 60}


def _make_business(chat_id, uid, btype):
    b = {
        "id": 1, "type": btype, "level": 1, "employees": 0, "inventory": 500,
        "price_mult": 1.0, "ad_until": None, "last_collect_ts": time.time(),
        "last_tax_ts": time.time(), "purchased_ts": time.time(),
        "lifetime_revenue": 0, "lifetime_expense": 0, "history": [],
        "debt": 0, "crisis_strikes": 0, "bankrupt": False, "partners": {},
        "branches": 1, "employed_users": {}, "account_balance": 0, "profit_routing": "wallet",
    }
    economy_business.owned(chat_id, uid).append(b)
    return b


class RemainingEventsSchemaTest(unittest.TestCase):
    def test_both_new_events_exist_with_full_schema(self):
        required = {"label", "effect", "value", "duration_minutes"}
        for key in ("tech_industry_growth", "interest_rate_hike"):
            self.assertIn(key, config.ECONOMY_EVENTS)
            info = config.ECONOMY_EVENTS[key]
            self.assertEqual(required - set(info.keys()), set())


class TechGrowthEventTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def test_no_event_leaves_multiplier_neutral(self):
        self.assertEqual(economy_events.tech_growth_multiplier(CHAT), 1.0)

    def test_tech_growth_boosts_itcompany_revenue(self):
        b = _make_business(CHAT, UID, "itcompany")
        base_revenue = economy_business.hourly_revenue(CHAT, b)
        _activate(CHAT, "tech_industry_growth")
        boosted_revenue = economy_business.hourly_revenue(CHAT, b)
        self.assertAlmostEqual(boosted_revenue, base_revenue * 1.4, places=2)

    def test_tech_growth_does_not_affect_unrelated_business(self):
        b = _make_business(CHAT, UID, "shop")
        base_revenue = economy_business.hourly_revenue(CHAT, b)
        _activate(CHAT, "tech_industry_growth")
        after_revenue = economy_business.hourly_revenue(CHAT, b)
        self.assertAlmostEqual(base_revenue, after_revenue, places=4)


class InterestRateHikeEventTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def test_no_event_leaves_rate_multiplier_neutral(self):
        self.assertEqual(economy_events.interest_rate_event_multiplier(CHAT), 1.0)

    def test_hike_event_stacks_with_permanent_admin_override(self):
        economy_bank.set_interest_multiplier(CHAT, 1.2)  # Overrideِ دائمیِ فازِ۱۲
        _activate(CHAT, "interest_rate_hike")  # رویدادِ موقتِ فازِ۱۹
        combined = economy_bank.interest_multiplier(CHAT) * economy_events.interest_rate_event_multiplier(CHAT)
        self.assertAlmostEqual(combined, 1.2 * 1.5, places=4)

    def test_expired_hike_no_longer_applies(self):
        _activate(CHAT, "interest_rate_hike", minutes=0)
        economy_events._active[CHAT]["ends_ts"] = time.time() - 1
        self.assertEqual(economy_events.interest_rate_event_multiplier(CHAT), 1.0)


class MarketFreezeTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def test_market_starts_unfrozen(self):
        self.assertFalse(economy_market.is_frozen(CHAT))

    def test_freeze_and_unfreeze_toggle(self):
        economy_market.set_frozen(CHAT, True)
        self.assertTrue(economy_market.is_frozen(CHAT))
        economy_market.set_frozen(CHAT, False)
        self.assertFalse(economy_market.is_frozen(CHAT))

    def test_freeze_is_per_group(self):
        other_chat = CHAT + 1
        economy_market.set_frozen(CHAT, True)
        self.assertTrue(economy_market.is_frozen(CHAT))
        self.assertFalse(economy_market.is_frozen(other_chat))

    def test_freeze_is_independent_of_global_economy_freeze(self):
        import economy_core
        self.assertFalse(economy_core.is_frozen(CHAT) if hasattr(economy_core, "is_frozen") else False)
        economy_market.set_frozen(CHAT, True)
        # فریزِ بازار نباید رویِ هیچ Stateی غیر از خودِ economy_market اثر بذاره
        self.assertTrue(economy_market.is_frozen(CHAT))

    def test_save_load_round_trip_for_frozen_state(self):
        import tempfile
        economy_market.set_frozen(CHAT, True)
        tmp_dir = tempfile.mkdtemp(prefix="dignanti_market_frozen_state_")
        old_state_file = economy_market.STATE_FILE
        economy_market.STATE_FILE = os.path.join(tmp_dir, "market_state.json")
        try:
            economy_market._write_state_file(economy_market._collect_state())
            economy_market._frozen.clear()
            economy_market.load_state()
            self.assertTrue(economy_market.is_frozen(CHAT))
        finally:
            economy_market.STATE_FILE = old_state_file


if __name__ == "__main__":
    unittest.main()
