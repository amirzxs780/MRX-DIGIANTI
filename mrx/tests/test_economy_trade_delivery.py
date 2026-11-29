# -*- coding: utf-8 -*-
"""
DIGNANTI V18 — تست‌های فاز ۲۰ (زمانِ تحویلِ قراردادِ تجاری)
================================================================
اجرا (از ریشه‌ی پروژه - پوشه‌ی mrx):
    python3 -m unittest tests.test_economy_trade_delivery -v
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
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

import economy_core  # noqa: E402
import economy_trade  # noqa: E402

CHAT = 22022
SELLER = 1
BUYER = 2
COMMODITY = "food"


def _reset_all():
    economy_core._bank.clear()
    economy_core._total_deposited.clear()
    economy_core._total_withdrawn.clear()
    economy_core._source_totals.clear()
    economy_core._sink_totals.clear()
    economy_core._net_worth_sources.clear()
    economy_core._frozen_chats.clear()
    economy_core._ledger.clear()
    economy_core._ledger_order.clear()
    economy_core._ledger_by_user.clear()
    economy_core._idempotency_index.clear()
    economy_core._rollback_locks = type(economy_core._rollback_locks)()

    _stub_bot._wallet.clear()
    _stub_bot._xp.clear()
    _stub_bot._achievements.clear()
    _stub_bot._known_members.clear()

    economy_trade._holdings.clear()
    economy_trade._contracts.clear()
    economy_trade._next_contract_id.clear()

    journal_dir = tempfile.mkdtemp(prefix="dignanti_delivery_test_journal_")
    economy_core.WALLET_JOURNAL_FILE = os.path.join(journal_dir, "wallet_journal.jsonl")


def arun(coro):
    return asyncio.run(coro)


class InstantDeliveryRegressionTest(unittest.TestCase):
    """تضمینِ اینکه delivery_minutes=0 (پیش‌فرض) دقیقاً رفتارِ قدیمیه."""

    def setUp(self):
        _reset_all()

    def test_default_delivery_is_instant(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, COMMODITY, 50))
        c = economy_trade.offer_contract(CHAT, SELLER, BUYER, COMMODITY, 20, 100)
        self.assertEqual(c["delivery_minutes"], 0)

        arun(economy_core.add_coins(CHAT, BUYER, 10_000, kind="REWARD"))
        accepted = arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(economy_trade.get_holding(CHAT, BUYER, COMMODITY), 20)  # فوری رسید


class DelayedDeliveryTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def _setup_contract(self, delivery_minutes):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, COMMODITY, 50))
        c = economy_trade.offer_contract(CHAT, SELLER, BUYER, COMMODITY, 20, 100, delivery_minutes=delivery_minutes)
        arun(economy_core.add_coins(CHAT, BUYER, 10_000, kind="REWARD"))
        return c

    def test_accept_with_delivery_time_does_not_deliver_immediately(self):
        c = self._setup_contract(60)
        accepted = arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        self.assertEqual(accepted["status"], "in_transit")
        self.assertEqual(economy_trade.get_holding(CHAT, BUYER, COMMODITY), 0)

    def test_payment_happens_immediately_even_with_delivery_time(self):
        c = self._setup_contract(60)
        wallet_before = economy_core.get_wallet(CHAT, BUYER)
        arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        self.assertEqual(economy_core.get_wallet(CHAT, BUYER), wallet_before - 20 * 100)

    def test_deliver_before_due_time_raises(self):
        c = self._setup_contract(60)
        arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        with self.assertRaises(economy_trade.TradeError):
            economy_trade.deliver_contract(CHAT, c["id"])

    def test_deliver_after_due_time_succeeds(self):
        c = self._setup_contract(60)
        arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        economy_trade._contracts[CHAT][c["id"]]["delivery_ts"] = time.time() - 1
        delivered = economy_trade.deliver_contract(CHAT, c["id"])
        self.assertEqual(delivered["status"], "delivered")
        self.assertEqual(economy_trade.get_holding(CHAT, BUYER, COMMODITY), 20)

    def test_lazy_delivery_via_my_contracts(self):
        c = self._setup_contract(60)
        arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        economy_trade._contracts[CHAT][c["id"]]["delivery_ts"] = time.time() - 1
        # دیدنِ «قراردادهای من» باید خودکار تحویل بده
        economy_trade.my_contracts(CHAT, BUYER)
        self.assertEqual(economy_trade._contracts[CHAT][c["id"]]["status"], "delivered")
        self.assertEqual(economy_trade.get_holding(CHAT, BUYER, COMMODITY), 20)

    def test_rejects_negative_delivery_minutes(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, COMMODITY, 50))
        with self.assertRaises(economy_trade.TradeError):
            economy_trade.offer_contract(CHAT, SELLER, BUYER, COMMODITY, 20, 100, delivery_minutes=-5)

    def test_rejects_excessive_delivery_minutes(self):
        import config
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, COMMODITY, 50))
        with self.assertRaises(economy_trade.TradeError):
            economy_trade.offer_contract(
                CHAT, SELLER, BUYER, COMMODITY, 20, 100,
                delivery_minutes=config.TRADE_MAX_DELIVERY_MINUTES + 1,
            )

    def test_cannot_double_deliver(self):
        c = self._setup_contract(60)
        arun(economy_trade.accept_contract(CHAT, BUYER, c["id"]))
        economy_trade._contracts[CHAT][c["id"]]["delivery_ts"] = time.time() - 1
        economy_trade.deliver_contract(CHAT, c["id"])
        with self.assertRaises(economy_trade.TradeError):
            economy_trade.deliver_contract(CHAT, c["id"])

    def test_format_offers_text_shows_delivery_note(self):
        c = self._setup_contract(45)
        text = economy_trade.format_offers_text(CHAT, BUYER)
        self.assertIn("۴۵" if False else "45", text)  # عددِ دقیقه باید توی متن باشه


if __name__ == "__main__":
    unittest.main()
