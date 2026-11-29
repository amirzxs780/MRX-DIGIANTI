# -*- coding: utf-8 -*-
"""
📋 Log Engine — ماژول مرکزی لاگ‌گیری دقیق و پرجزییات.

هدف این ماژول: استانداردسازیِ فرمتِ همه‌ی پیام‌های لاگی که برای ادمین‌های اصلی،
به کانال/گروه لاگ (config.ADMIN_LOG_CHANNEL_ID) فرستاده می‌شن؛ طوری که هر پیامِ
لاگ، صرف‌نظر از این‌که از کدوم بخش ربات (مادریشن، لاک، پرج و ...) اومده، همیشه
شاملِ این بخش‌ها باشه:

  • عنوان + ایموجیِ مخصوصِ نوعِ اکشن
  • اطلاعاتِ گروه (نام گروه + آیدیِ عددیِ گروه)
  • اطلاعاتِ «کاربرِ هدف»: نامِ نمایشی + آیدیِ عددی + یوزرنیم (اگه داشته باشه، وگرنه
    صریحاً نوشته می‌شه «ثبت‌نشده» - هیچ‌وقت حدس زده نمی‌شه)
  • اطلاعاتِ «مجری/ادمین»: همون سه مورد بالا برای کسی که اکشن رو زده
  • جزییاتِ اضافه (دلیل، مدت، تعداد، امتیازِ ریسک و ...) به‌صورتِ لیستِ کلید/مقدار
  • زمانِ دقیقِ ثبت (تاریخ + ساعت، به‌وقتِ تهران)

طراحی عمداً سبک و بدونِ وابستگیِ سطح-ماژول به bot.py هست (import bot فقط داخلِ
خودِ توابع انجام می‌شه) تا از Circular Import جلوگیری بشه - دقیقاً همون الگویی
که بقیه‌ی ماژول‌های پروژه (lock_engine، purge_engine، moderation_engine) ازش
استفاده می‌کنن.

نکته‌ی مهم درباره‌ی یوزرنیم: تلگرام هیچ تضمینی نمی‌ده که ربات بتونه برای هر
کاربرِ دلخواه (مخصوصاً وقتی فقط با آیدیِ عددی و بدون ریپلای مشخص شده) یوزرنیمش
رو بگیره، چون این ماژول برای جلوگیری از کندشدنِ دستورها (طبق همون فلسفه‌ای که
خودِ پروژه توی promote_command دنبال می‌کنه: حذفِ رفت‌وبرگشت‌های اضافه به سرورِ
تلگرام) یه فراخوانیِ API جداگانه برای یوزرنیم نمی‌زنه؛ به‌جاش از کشِ داخلیِ خودِ
bot.py (``_user_known_usernames`` / ``_chat_titles``) که از پیام‌های واقعیِ
قبلیِ کاربر پر شده استفاده می‌کنه. اگه کاربر قبلاً دیده نشده باشه، یوزرنیم
به‌صراحت «ثبت‌نشده» نوشته می‌شه - نه خالی، نه حدسی.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger("log_engine")

# به‌وقتِ تهران (UTC+03:30) - مستقل از تایم‌زونِ سرور، چون این لاگ برای ادمین‌های
# فارسی‌زبانه و باید همیشه با ساعتِ محلیِ خودشون نمایش داده بشه.
_TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def _now_str() -> str:
    return datetime.now(_TEHRAN_TZ).strftime("%Y/%m/%d - %H:%M:%S")


def _cached_username(user_id: int | None) -> str | None:
    """یوزرنیمِ کش‌شده‌ی یه کاربر رو (اگه قبلاً دیده شده باشه) بدونِ زدنِ API برمی‌گردونه."""
    if user_id is None:
        return None
    try:
        import bot as host
        return host._user_known_usernames.get(user_id)
    except Exception:
        return None


def _cached_chat_title(chat_id: int | None) -> str | None:
    if chat_id is None:
        return None
    try:
        import bot as host
        return host._chat_titles.get(chat_id)
    except Exception:
        return None


class Entity:
    """نگه‌دارنده‌ی اطلاعاتِ یه کاربرِ تلگرامی، فقط برای فرمتِ یکسانِ لاگ (نه ذخیره‌سازی)."""

    __slots__ = ("id", "name", "username")

    def __init__(self, user_id: int | None = None, name: str | None = None,
                 username: str | None = None):
        self.id = user_id
        self.name = name
        # اگه یوزرنیم صریحاً داده نشده، سعی می‌کنیم از کشِ شناخته‌شده پرش کنیم.
        self.username = username or _cached_username(user_id)

    @classmethod
    def from_tg_user(cls, tg_user) -> "Entity | None":
        """از روی یه شیِ User واقعیِ python-telegram-bot (که خودش username رو داره)."""
        if tg_user is None:
            return None
        name = tg_user.first_name or None
        last = getattr(tg_user, "last_name", None)
        if last:
            name = f"{name} {last}".strip() if name else last
        return cls(tg_user.id, name, getattr(tg_user, "username", None))

    def block(self, label: str) -> str:
        name = self.name or "—"
        uid = self.id if self.id is not None else "—"
        uname = f"@{self.username}" if self.username else "ثبت‌نشده"
        return (
            f"{label}\n"
            f"    • نام: {name}\n"
            f"    • آیدی عددی: {uid}\n"
            f"    • یوزرنیم: {uname}"
        )


def _coerce(entity) -> "Entity | None":
    """هم Entity و هم یه شیِ خامِ User تلگرام رو قبول می‌کنه."""
    if entity is None or isinstance(entity, Entity):
        return entity
    return Entity.from_tg_user(entity)


def build_log_text(
    *,
    title: str,
    emoji: str = "📋",
    chat_id: int | None = None,
    chat_title: str | None = None,
    target=None,
    actor=None,
    details: dict | None = None,
    note: str | None = None,
) -> str:
    """متنِ کاملِ یه پیامِ لاگِ پرجزییات رو می‌سازه (بدونِ ارسال)."""
    target = _coerce(target)
    actor = _coerce(actor)
    if chat_title is None:
        chat_title = _cached_chat_title(chat_id)

    lines = [f"{emoji} {title}", "―――――――――――――――――――"]

    if chat_id is not None:
        lines.append(f"💬 گروه: {chat_title or 'نامشخص'}")
        lines.append(f"    • آیدی عددی گروه: {chat_id}")

    if target is not None:
        lines.append("")
        lines.append(target.block("👤 کاربر هدف:"))

    if actor is not None:
        lines.append("")
        lines.append(actor.block("👮 مجری/ادمین:"))

    if details:
        shown = {k: v for k, v in details.items() if v not in (None, "")}
        if shown:
            lines.append("")
            lines.append("📎 جزییات:")
            for k, v in shown.items():
                lines.append(f"    • {k}: {v}")

    if note:
        lines.append("")
        lines.append(f"📝 یادداشت: {note}")

    lines.append("")
    lines.append(f"🕒 زمان ثبت: {_now_str()}")
    return "\n".join(lines)


async def send_log(context, chat_id: int, text: str) -> None:
    """متنِ آماده‌شده رو به کانال/گروهِ لاگِ ادمین می‌فرسته (از طریقِ
    bot._log_admin_action که خودش ADMIN_LOG_CHANNEL_ID رو چک می‌کنه).
    prefixed=False می‌دیم چون متنِ این ماژول از قبل شاملِ اطلاعاتِ کاملِ گروهه."""
    try:
        import bot as host
    except Exception:
        logger.warning("ماژول bot در دسترس نیست؛ لاگ ارسال نشد.")
        return
    try:
        await host._log_admin_action(context, chat_id, text, prefixed=False)
    except Exception as e:
        logger.warning(f"ارسال لاگ متمرکز ناموفق بود: {e}")


async def log_event(
    context,
    chat_id: int,
    *,
    title: str,
    emoji: str = "📋",
    chat_title: str | None = None,
    target=None,
    actor=None,
    details: dict | None = None,
    note: str | None = None,
) -> None:
    """میانبرِ build_log_text + send_log - نقطه‌ی ورودیِ اصلیِ بقیه‌ی ماژول‌ها."""
    text = build_log_text(
        title=title, emoji=emoji, chat_id=chat_id, chat_title=chat_title,
        target=target, actor=actor, details=details, note=note,
    )
    await send_log(context, chat_id, text)
