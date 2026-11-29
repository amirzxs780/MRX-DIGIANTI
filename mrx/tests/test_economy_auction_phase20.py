# -*- coding: utf-8 -*-
"""
DIGNANTI V18 — تست‌های فاز ۲۰ (مزایده‌ی سهام و کالا)
================================================================
اجرا (از ریشه‌ی پروژه - پوشه‌ی mrx):
    python3 -m unittest tests.test_economy_auction_phase20 -v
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

import config  # noqa: E402
import economy_core  # noqa: E402
import economy_business  # noqa: E402
import economy_stock  # noqa: E402
import economy_trade  # noqa: E402
import economy_auction  # noqa: E402

CHAT = 21021
SELLER = 1
BIDDER = 2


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

    economy_business._businesses.clear()
    economy_business._next_id.clear()
    economy_stock._companies.clear()
    economy_stock._next_company_id.clear()
    economy_stock._holdings.clear()
    economy_stock._history.clear()
    economy_trade._holdings.clear()
    economy_trade._contracts.clear()
    economy_trade._next_contract_id.clear()

    economy_auction._auctions.clear()
    economy_auction._next_auction_id.clear()
    economy_auction._auction_locks.clear()

    journal_dir = tempfile.mkdtemp(prefix="dignanti_auction20_test_journal_")
    economy_core.WALLET_JOURNAL_FILE = os.path.join(journal_dir, "wallet_journal.jsonl")


def arun(coro):
    return asyncio.run(coro)


def _make_business(chat_id, uid, btype="shop"):
    b = {
        "id": economy_business._new_id(chat_id, uid), "type": btype, "level": 1,
        "employees": 0, "inventory": 0, "price_mult": 1.0, "ad_until": None,
        "last_collect_ts": time.time(), "last_tax_ts": time.time(), "purchased_ts": time.time(),
        "lifetime_revenue": 0, "lifetime_expense": 0, "history": [],
        "debt": 0, "crisis_strikes": 0, "bankrupt": False, "partners": {},
        "branches": 1, "employed_users": {}, "account_balance": 0, "profit_routing": "wallet",
    }
    economy_business.owned(chat_id, uid).append(b)
    return b


class StockAuctionTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def _setup_company(self):
        b = _make_business(CHAT, SELLER)
        company = arun(economy_stock.go_public(CHAT, SELLER, b["id"]))
        return company

    def test_create_stock_auction_escrows_shares(self):
        company = self._setup_company()
        held_before = economy_stock._holdings[CHAT][company["id"]][SELLER]
        a = economy_auction.create_auction(CHAT, SELLER, "stock", company["id"], 1000, 30, qty=50)
        held_after = economy_stock._holdings[CHAT][company["id"]].get(SELLER, 0)
        self.assertEqual(held_after, held_before - 50)
        self.assertEqual(a["asset"]["qty"], 50)
        self.assertEqual(a["asset_ref"], company["id"])

    def test_cannot_auction_more_shares_than_owned(self):
        company = self._setup_company()
        held = economy_stock._holdings[CHAT][company["id"]][SELLER]
        with self.assertRaises(economy_auction.AuctionError):
            economy_auction.create_auction(CHAT, SELLER, "stock", company["id"], 1000, 30, qty=held + 1000)

    def test_stock_auction_requires_qty(self):
        company = self._setup_company()
        with self.assertRaises(economy_auction.AuctionError):
            economy_auction.create_auction(CHAT, SELLER, "stock", company["id"], 1000, 30, qty=0)

    def test_winning_stock_auction_transfers_shares_and_payment(self):
        company = self._setup_company()
        seller_wallet_before = economy_core.get_wallet(CHAT, SELLER)  # شاملِ سرمایه‌ی IPOـه
        a = economy_auction.create_auction(CHAT, SELLER, "stock", company["id"], 1000, 10, qty=30)
        arun(economy_core.add_coins(CHAT, BIDDER, 10_000, kind="REWARD"))
        arun(economy_auction.place_bid(CHAT, BIDDER, a["id"], 2000))

        economy_auction._auctions[CHAT][a["id"]]["end_ts"] = time.time() - 1
        arun(economy_auction.maybe_settle_all(CHAT))

        settled = economy_auction.get_auction(CHAT, a["id"])
        self.assertEqual(settled["status"], "ended_sold")
        self.assertEqual(economy_stock._holdings[CHAT][company["id"]].get(BIDDER, 0), 30)
        self.assertEqual(economy_core.get_wallet(CHAT, SELLER), seller_wallet_before + 2000)

    def test_unsold_stock_auction_returns_shares_to_seller(self):
        company = self._setup_company()
        held_before = economy_stock._holdings[CHAT][company["id"]][SELLER]
        a = economy_auction.create_auction(CHAT, SELLER, "stock", company["id"], 1000, 10, qty=30)
        economy_auction._auctions[CHAT][a["id"]]["end_ts"] = time.time() - 1
        arun(economy_auction.maybe_settle_all(CHAT))

        settled = economy_auction.get_auction(CHAT, a["id"])
        self.assertEqual(settled["status"], "ended_unsold")
        self.assertEqual(economy_stock._holdings[CHAT][company["id"]][SELLER], held_before)


class CommodityAuctionTest(unittest.TestCase):
    def setUp(self):
        _reset_all()

    def test_create_commodity_auction_escrows_holding(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, "food", 100))
        held_before = economy_trade.get_holding(CHAT, SELLER, "food")

        a = economy_auction.create_auction(CHAT, SELLER, "commodity", "food", 500, 30, qty=40)
        held_after = economy_trade.get_holding(CHAT, SELLER, "food")
        self.assertEqual(held_after, held_before - 40)
        self.assertEqual(a["asset_ref"], "food")

    def test_cannot_auction_more_commodity_than_held(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, "food", 20))
        with self.assertRaises(economy_auction.AuctionError):
            economy_auction.create_auction(CHAT, SELLER, "commodity", "food", 500, 30, qty=1000)

    def test_winning_commodity_auction_transfers_units(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, "food", 100))
        a = economy_auction.create_auction(CHAT, SELLER, "commodity", "food", 500, 10, qty=50)

        arun(economy_core.add_coins(CHAT, BIDDER, 10_000, kind="REWARD"))
        arun(economy_auction.place_bid(CHAT, BIDDER, a["id"], 1000))
        economy_auction._auctions[CHAT][a["id"]]["end_ts"] = time.time() - 1
        arun(economy_auction.maybe_settle_all(CHAT))

        self.assertEqual(economy_trade.get_holding(CHAT, BIDDER, "food"), 50)

    def test_cancel_commodity_auction_returns_holding(self):
        arun(economy_core.add_coins(CHAT, SELLER, 1_000_000, kind="REWARD"))
        arun(economy_trade.bulk_buy(CHAT, SELLER, "food", 100))
        held_before = economy_trade.get_holding(CHAT, SELLER, "food")
        a = economy_auction.create_auction(CHAT, SELLER, "commodity", "food", 500, 30, qty=40)

        arun(economy_auction.cancel_auction(CHAT, SELLER, a["id"]))
        self.assertEqual(economy_trade.get_holding(CHAT, SELLER, "food"), held_before)

    def test_discrete_assets_still_work_after_extension(self):
        """رگرسیونِ صریح: مزایده‌ی ملک/خودرو/کسب‌وکار (فازِ۳ب) نباید با این
        گسترش خراب شده باشه."""
        b = _make_business(CHAT, SELLER)
        a = economy_auction.create_auction(CHAT, SELLER, "business", b["id"], 1000, 30)
        self.assertNotIn(b, economy_business.owned(CHAT, SELLER))
        self.assertIsNone(a["asset_ref"])


if __name__ == "__main__":
    unittest.main()
