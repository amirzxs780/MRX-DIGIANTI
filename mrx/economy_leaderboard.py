# -*- coding: utf-8 -*-
"""
XERON ECONOMY LEADERBOARDS — فاز ۸ (Module 23)
======================================================
هیچ State جدیدی نگه نمی‌داره — مستقیم از دیکشنری‌های per-user موجود توی
بقیه‌ی ماژول‌های Economy می‌خونه و لحظه‌ای Rank می‌سازه. برای گروه‌های خیلی
بزرگ ممکنه کند بشه، ولی برای یه Bot گروه شخصی (طبق درخواست خودتون) کاملاً
کافیه؛ اگه لازم شد، فازهای بعد می‌تونن Cache روش اضافه کنن.

نمایش به‌صورت کارتِ لوکس (باکس عنوان + تعداد واجدین شرایط + واحدِ هر Category +
رتبه‌ی خودِ کاربر اگه توی Top نباشه) - هماهنگ با سبکِ کارت‌های XP/Profile/Activity.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

import config
import economy_core

logger = logging.getLogger("economy_leaderboard")

CATEGORY_ALIASES = {
    "ثروت": "wealth", "بانک": "bank", "ترید": "trading", "تریدر": "trading",
    "شغل": "job", "شهر": "city", "املاک": "property", "پت": "pet",
    "دزد": "theft", "بازی": "game", "رپ": "reputation", "رپیوتیشن": "reputation",
    "دستاورد": "achievement",
}

# واحدِ نمایشیِ هر Category - کنار مقدار چاپ می‌شه تا عدد خشک نباشه.
CATEGORY_UNITS = {
    "wealth": config.CURRENCY_NAME,
    "bank": config.CURRENCY_NAME,
    "trading": config.CURRENCY_NAME,
    "job": "سطح شغلی",
    "city": config.CURRENCY_NAME,
    "property": config.CURRENCY_NAME,
    "pet": "برد",
    "theft": "سرقت موفق",
    "game": "برد",
    "reputation": "امتیاز",
    "achievement": "دستاورد",
}

DIVIDER = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
BRAND_FOOTER = "    𓆩 𝐃𝐈𝐆𝐈𝐀𝐍𝐓𝐈 𓆪"


def _known_users(chat_id: int) -> set[int]:
    host = economy_core._host()
    return set(host._wallet.get(chat_id, {}).keys())


def _category_values(chat_id: int, category: str) -> dict[int, float]:
    """uid -> عدد رتبه‌بندی، بسته به Category. هر بخش کاملاً Fail-Safe (اگه ماژول
    مربوطه در دسترس نبود یا خطا داد، دیکشنری خالی برمی‌گردونه، کل سیستم کرش نمی‌کنه)."""
    try:
        if category == "wealth":
            return {uid: economy_core.get_net_worth(chat_id, uid) for uid in _known_users(chat_id)}
        if category == "bank":
            return {uid: economy_core.get_bank_balance(chat_id, uid) for uid in _known_users(chat_id)}
        if category == "trading":
            import economy_market
            return {uid: s.get("total_profit", 0) for uid, s in economy_market._trading[chat_id].items()}
        if category == "job":
            import economy_jobs
            return {uid: economy_jobs.total_job_level(chat_id, uid) for uid in economy_jobs._job_progress[chat_id]}
        if category == "city":
            import economy_city
            return {uid: economy_city.city_value(c) for uid, c in economy_city._cities[chat_id].items()}
        if category == "property":
            import economy_property
            return {uid: economy_property.get_property_value(chat_id, uid) for uid in economy_property._properties[chat_id]}
        if category == "pet":
            import economy_pet
            return {uid: p.get("wins", 0) for uid, p in economy_pet._pets[chat_id].items()}
        if category == "theft":
            import economy_theft
            return {uid: s.get("successes", 0) for uid, s in economy_theft._thief_stats[chat_id].items()}
        if category == "game":
            import economy_games
            return {uid: s.get("wins", 0) for uid, s in economy_games._stats[chat_id].items()}
        if category == "reputation":
            import profile_engine
            return dict(profile_engine._reputation[chat_id])
        if category == "achievement":
            host = economy_core._host()
            return {uid: len(s) for uid, s in host._achievements.get(chat_id, {}).items()}
    except Exception as e:
        logger.warning(f"محاسبه‌ی رتبه‌بندی {category} ناموفق بود: {e}")
    return {}


async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """برترین‌ها [نوع] / /leaderboard <category> — کارتِ لوکسِ رتبه‌بندیِ اقتصادی."""
    host = _host_module()
    chat = update.effective_chat
    message = update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        await message.reply_text("این دستور فقط توی گروه کار می‌کنه.")
        return
    if not host.get_setting(chat.id, "economy_enabled"):
        await message.reply_text("اقتصاد گروه خاموشه.")
        return

    args = context.args or []
    category = "wealth"
    if args:
        arg = args[0].strip()
        category = CATEGORY_ALIASES.get(arg, arg if arg in config.LEADERBOARD_CATEGORIES else "wealth")

    label = config.LEADERBOARD_CATEGORIES.get(category, "💰 ثروتمندترین")
    unit = CATEGORY_UNITS.get(category, "")
    values = _category_values(chat.id, category)
    limit = getattr(config, "LEADERBOARD_DISPLAY_COUNT", 10)

    ranking = sorted(values.items(), key=lambda kv: kv[1], reverse=True)
    ranking = [(uid, v) for uid, v in ranking if v > 0]
    top = ranking[:limit]
    top_ids = {uid for uid, _v in top}
    unit_part = f" {unit}" if unit else ""

    medals = ["🥇", "🥈", "🥉"]
    board_lines = []
    for i, (uid, value) in enumerate(top):
        name = host._user_display_names.get(uid, str(uid))
        prefix = medals[i] if i < 3 else f"{i + 1}."
        board_lines.append(f"{prefix} {name} — {value:,.0f}{unit_part}")

    total_members = await host._get_panel_member_count(context, chat.id)
    member_line = (
        f"👥 {len(ranking):,} از {total_members:,} عضو واجد شرایط\n"
        if total_members else f"👥 {len(ranking):,} نفر واجد شرایط\n"
    )
    header_section = (
        "╔═══════════════════════════╗\n"
        "      🏆 𝐓𝐎𝐏 𝐄𝐂𝐎𝐍𝐎𝐌𝐘 🏆\n"
        "╚═══════════════════════════╝\n\n"
        f"{label}\n"
        + member_line
    )
    board_section = "\n" + ("\n".join(board_lines) if board_lines else "هنوز کسی توی این رده‌بندی نیست.")

    footer_lines = []
    requester = update.effective_user
    if requester and requester.id not in top_ids:
        r_value = dict(ranking).get(requester.id)
        if r_value:
            r_rank = next((i + 1 for i, (u, _v) in enumerate(ranking) if u == requester.id), None)
            footer_lines.append(f"⚡ رتبه‌ی تو: #{r_rank} — {r_value:,.0f}{unit_part}")

    names = "، ".join(CATEGORY_ALIASES.keys())
    footer_lines.append(f"📌 دسته‌های دیگه: «برترین‌ها [نوع]» — مثلاً {names}")
    footer_section = "\n\n" + "\n".join(footer_lines) + "\n\n" + BRAND_FOOTER

    await message.reply_text(header_section + board_section + footer_section)


async def richest_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ثروتمندان / /richest"""
    context.args = []
    await leaderboard_command(update, context)


async def my_rank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """رتبه اقتصاد / /myrank — رتبه‌ی شخصی توی چند دسته‌ی کلیدی، به‌صورت کارتِ لوکس."""
    host = _host_module()
    chat = update.effective_chat
    message = update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        await message.reply_text("این دستور فقط توی گروه کار می‌کنه.")
        return
    uid = update.effective_user.id

    rows = []
    for category in ("wealth", "job", "trading", "theft", "pet", "achievement"):
        values = _category_values(chat.id, category)
        if uid not in values or values[uid] <= 0:
            continue
        # فقط کسایی که مقدارشون مثبته حساب می‌شن - دقیقاً همون معیاری که
        # «برترین‌ها»/leaderboard_command برای «نفرِ واجد شرایط» استفاده می‌کنه،
        # تا عدد #رتبه و «از X نفر» اینجا با اونجا یکی باشه.
        ranking = sorted(((u, v) for u, v in values.items() if v > 0), key=lambda kv: kv[1], reverse=True)
        rank = next((i + 1 for i, (u, _v) in enumerate(ranking) if u == uid), None)
        total = len(ranking)
        label = config.LEADERBOARD_CATEGORIES.get(category, category)
        unit = CATEGORY_UNITS.get(category, "")
        unit_part = f" {unit}" if unit else ""
        frac = (total - rank) / (total - 1) if total > 1 else 1.0
        bar = host._activity_luxury_bar(frac, width=10)
        rows.append(
            f"{label}\n"
            f"   #{rank} از {total:,}  {bar}\n"
            f"   مقدار: {values[uid]:,.0f}{unit_part}"
        )

    header_section = (
        "╔═══════════════════════════╗\n"
        "   📊 𝐌𝐘 𝐄𝐂𝐎𝐍𝐎𝐌𝐘 𝐑𝐀𝐍𝐊 📊\n"
        "╚═══════════════════════════╝\n"
    )
    if not rows:
        body = "\nهنوز توی هیچ رده‌بندی‌ای جایی نداری؛ شروع کن!\n"
    else:
        body = "\n" + f"\n{DIVIDER}\n".join(rows) + "\n"

    await message.reply_text(header_section + body + "\n" + BRAND_FOOTER)


def _host_module():
    import bot as host
    return host
