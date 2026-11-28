# -*- coding: utf-8 -*-
"""
╔════════════════════════════════════════════════════════════╗
║   ART TRAVEL HOTEL — Toshkent  |  Telegram booking bot     ║
║   Tillar: 🇺🇿 O'zbekcha · 🇬🇧 English · 🇷🇺 Русский           ║
╚════════════════════════════════════════════════════════════╝

ISHGA TUSHIRISH
    1) pip install -r requirements.txt
    2) Pastdagi BOT_TOKEN ga @BotFather bergan tokenni qo'ying
    3) Botga /myid yozing, chiqqan raqamni ADMIN_IDS ga qo'shing
    4) python bot.py

Hamma narsa shu faylda: mehmon uchun bron avtomatlashtirilgan,
admin panel ham bot ichida (/admin). Ma'lumotlar art_travel.db (SQLite)
faylida saqlanadi — u avtomatik yaratiladi.
"""

import asyncio
import calendar
import csv
import html
import io
import logging
import os
import re
import sqlite3
import warnings
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from telegram import (
    BotCommand,
    BotCommandScopeChat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from telegram.warnings import PTBUserWarning
from aiohttp import web

warnings.filterwarnings("ignore", category=PTBUserWarning)

# ════════════════════════════════════════════════════════════════
# ⚙️  SOZLAMALAR  (faqat shu yerni tahrirlang)
# ════════════════════════════════════════════════════════════════
BOT_TOKEN = os.getenv("9039098281:AAHSKGn8gadbFIdfqGtphMeMrPlilK9AOzA", "").strip()

# Adminlarning Telegram ID raqamlari. Masalan: {123456789, 987654321}
# ID ni bilish uchun botga /myid yuboring.
ADMIN_IDS = {int(x) for x in re.split(r"[,\s]+", os.getenv("ADMIN_IDS", "8373297640, 8740354700, 8187852354")) if x.isdigit()}
# ADMIN_IDS = {8373297640, 8740354700, 8187852354}

DB_PATH = os.getenv("DB_PATH", "art_travel.db")

# Mehmonxona ma'lumotlari (ochiq manbalardan; bron qilishdan oldin tasdiqlang!)
HOTEL = {
    "name": "Art Travel Hotel",
    "address": "Toshkent, Mirobod tumani, Katta Mirobod ko'chasi, 30A",
    "phone1": "+998 95 140 00 30",
    "phone2": "+998 93 967 05 05",
    "email": "arttravelpremiim24@gmail.com",
    "site": "https://art-travel-hotel.netlify.app/",
    "map": "https://maps.google.com/maps?q=41.289423,69.266439&ll=41.289423,69.266439&z=16",
    "lat": 41.289423,
    "lon": 69.266439,
    "telegram": "ArtTravel24hotel",
    "check_in": "14:00",
    "check_out": "12:00",
}

MAX_NIGHTS = 30          # bir bronda eng ko'p kecha
MAX_AHEAD_DAYS = 365     # necha kun oldinga bron qilish mumkin

# kod, maydon (m²), sig'im (kishi), narx (so'm/kecha), xonalar soni
# Narxlar ochiq manbalardagi indikativ qiymatlar, xonalar soni — taxminiy.
# Ikkalasini ham /admin → "Xonalar va narxlar" orqali o'zgartiring.
ROOM_DEFAULTS = [
    ("SGL", 15, 1, 400_000, 4),
    ("DBL", 25, 2, 700_000, 6),
    ("TWN", 25, 2, 600_000, 5),
    ("FAM", 29, 4, 800_000, 3),
    ("TRP", 29, 3, 800_000, 3),
]

ROOM_NAMES = {
    "SGL": "Budget Single",
    "DBL": "Deluxe Double",
    "TWN": "Large Twin",
    "FAM": "Deluxe Family",
    "TRP": "Budget Triple",
}
ROOM_EMOJI = {"SGL": "🛏", "DBL": "💑", "TWN": "👫", "FAM": "👨‍👩‍👧", "TRP": "👥"}
ROOM_DESC = {
    "SGL": {
        "uz": "Bir kishilik shinam xona: konditsioner, Wi-Fi, TV, mini-muzlatgich, elektr choynak.",
        "en": "Cozy single room: A/C, Wi-Fi, TV, mini-fridge, electric kettle.",
        "ru": "Уютный одноместный номер: кондиционер, Wi-Fi, ТВ, мини-холодильник, чайник.",
    },
    "DBL": {
        "uz": "Keng ikki kishilik xona: hammom, fen, konditsioner, Smart TV, ovoz izolyatsiyasi, mikroto'lqinli pech, divan.",
        "en": "Spacious double: private bath, hairdryer, A/C, Smart TV, soundproofing, microwave, sofa.",
        "ru": "Просторный двухместный: ванная, фен, кондиционер, Smart TV, шумоизоляция, микроволновка, диван.",
    },
    "TWN": {
        "uz": "Ikki alohida yotoqli xona: konditsioner, Wi-Fi, Smart TV, ovoz izolyatsiyasi, muzlatgich, choynak.",
        "en": "Two separate beds: A/C, Wi-Fi, Smart TV, soundproofing, fridge, kettle.",
        "ru": "Две отдельные кровати: кондиционер, Wi-Fi, Smart TV, шумоизоляция, холодильник, чайник.",
    },
    "FAM": {
        "uz": "Oilaviy xona: katta yotoq va qo'shimcha o'rinlar, konditsioner, Wi-Fi, TV, muzlatgich, choynak.",
        "en": "Family room: large bed plus extra beds, A/C, Wi-Fi, TV, fridge, kettle.",
        "ru": "Семейный номер: большая кровать и доп. места, кондиционер, Wi-Fi, ТВ, холодильник, чайник.",
    },
    "TRP": {
        "uz": "Uch kishilik xona: 3 ta alohida yotoq, konditsioner, Wi-Fi, Smart TV, hammom, muzlatgich.",
        "en": "Triple room: 3 single beds, A/C, Wi-Fi, Smart TV, bathroom, fridge.",
        "ru": "Трёхместный: 3 односпальные кровати, кондиционер, Wi-Fi, Smart TV, ванная, холодильник.",
    },
}

# ════════════════════════════════════════════════════════════════
# 🌍  MATNLAR (uz / en / ru)
# ════════════════════════════════════════════════════════════════
CHOOSE_LANG = "🌍 Tilni tanlang • Choose language • Выберите язык"

T = {
    "uz": {
        "welcome": "✨ <b>Art Travel Hotel</b>ga xush kelibsiz, <b>{name}</b>!\n\nToshkentdagi nafis dam olish maskani. Xonani bir necha soniyada band qiling 👇",
        "menu_hint": "Kerakli bo'limni tanlang 👇",
        "lang_changed": "✅ Til o'zgartirildi: O'zbekcha 🇺🇿",
        "m_book": "🛎 Xona band qilish",
        "m_rooms": "🛏 Xonalar va narxlar",
        "m_about": "🏨 Mehmonxona haqida",
        "m_contact": "📍 Aloqa va manzil",
        "m_my": "📋 Bronlarim",
        "m_lang": "🌐 Til",
        "rooms_title": "🛏 <b>Xonalar va narxlar</b>\nNarxlar bir kecha uchun:",
        "per_night": "/ kecha",
        "nights": "{n} kecha",
        "cur": "so'm",
        "btn_book_now": "🛎 Band qilish",
        "about": (
            "🏨 <b>Art Travel Hotel</b> — Toshkent\n\n"
            "Zamonaviy uslubdagi shinam mehmonxona: Yakkasaroy va Mirobod tumanlari chegarasida, "
            "shahar markaziga yaqin.\n\n"
            "<b>Qulayliklar:</b>\n"
            "📶 Bepul Wi-Fi\n"
            "🍳 Restoran va nonushta (tarifga qarab)\n"
            "🏊 Yopiq basseyn\n"
            "🧖 Sauna\n"
            "🛎 24/7 resepshn\n"
            "🚗 Transfer (oldindan kelishiladi)\n"
            "🅿️ Avtoturargoh\n"
            "🧺 Kir yuvish xizmati\n"
            "🧳 Bagaj saqlash\n"
            "👨‍👩‍👧 Oilaviy xonalar\n"
            "🚭 Xonalarda chekish taqiqlangan\n"
            "🐾 Uy hayvonlari qabul qilinmaydi\n\n"
            "🕑 Check-in: <b>{ci}</b> dan\n"
            "🕛 Check-out: <b>{co}</b> gacha\n\n"
            "<b>Yaqin atrofda:</b>\n"
            "🌳 Seattle Peace Park — 1,1 km\n"
            "🎨 Amaliy san'at muzeyi — 1,8 km\n"
            "🛍 NEXT Mall — 2,3 km\n"
            "🎭 Navoiy teatri — 2,7 km\n"
            "🏛 Mustaqillik maydoni — 3,0 km\n"
            "🎡 Magic City — 3,1 km"
        ),
        "contact": "📍 <b>Manzil:</b> {address}\n\n📞 {p1}\n📞 {p2}\n✉️ {email}\n🕐 Har kuni 24/7",
        "btn_map": "🗺 Xaritada ochish",
        "btn_site": "🌐 Sayt",
        "btn_tg": "✈️ Telegram orqali bog'lanish",
        "ask_in": "📅 <b>Kelish sanasini tanlang</b> (check-in)",
        "ask_out": "📅 <b>Ketish sanasini tanlang</b> (check-out)\nKelish: <b>{ci}</b>",
        "ask_guests": "👥 <b>Necha mehmon bo'lasiz?</b>\n📅 {ci} → {co} · {nights}",
        "group_hint": "👨‍👩‍👧‍👦 Katta guruh bo'lsa, qo'ng'iroq qiling: {phone}",
        "rooms_header": "🛏 <b>Bo'sh xonalar</b>\n📅 {ci} → {co} · {nights} · 👥 {g}\n",
        "last_room": "⚡️ Oxirgi xona!",
        "no_rooms": "😔 Afsuski, tanlangan sanalarda {g} mehmon uchun bo'sh xona yo'q. Boshqa sanalarni sinab ko'ring.",
        "btn_other_dates": "📅 Boshqa sanalar",
        "btn_cancel": "✖️ Bekor qilish",
        "chosen": "✅ Tanlandi: <b>{room}</b>\n📅 {ci} → {co} · {nights}\n💰 {total}",
        "ask_name": "👤 <b>Ism-familiyangizni yozing:</b>",
        "bad_name": "❗️ Iltimos, ismingizni kiriting (2–60 belgi).",
        "ask_phone": "📞 <b>Telefon raqamingiz:</b>\nQuyidagi tugma orqali yuboring yoki yozing (masalan +998901234567).",
        "btn_phone": "📱 Raqamni yuborish",
        "bad_phone": "❗️ Raqam noto'g'ri. Namuna: +998901234567",
        "ask_comment": "💬 <b>Qo'shimcha istaklar bormi?</b>\n(kech kelish, bolalar kravati, transfer…)\nYozing yoki o'tkazib yuboring.",
        "btn_skip": "⏭ O'tkazib yuborish",
        "no_comment": "—",
        "summary": "🧾 <b>Bronni tasdiqlang</b>\n\n👤 {name}\n📞 {phone}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g}\n💬 {comment}\n\n💰 <b>Jami: {total}</b>\n<i>To'lov tafsilotlarini administrator aniqlashtiradi.</i>",
        "btn_confirm": "✅ Tasdiqlash",
        "booked_ok": "🎉 <b>So'rovingiz qabul qilindi!</b>\n\n🆔 Bron raqami: <b>#{id}</b>\nAdministrator tez orada tasdiqlaydi va siz bilan bog'lanadi. Natija shu yerda xabar qilinadi. 🔔",
        "slot_taken": "😔 Afsuski, bu xona hozirgina band bo'ldi. Iltimos, qaytadan urinib ko'ring.",
        "cancelled": "❌ Bekor qilindi.",
        "past_date": "⚠️ Bu sana o'tib ketgan.",
        "my_empty": "📋 Sizda hali bronlar yo'q.",
        "my_title": "📋 <b>Sizning bronlaringiz</b>",
        "my_item": "🆔 <b>#{id}</b> · {status}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g} · 💰 {total}",
        "status_pending": "⏳ Kutilmoqda",
        "status_confirmed": "✅ Tasdiqlangan",
        "status_rejected": "❌ Rad etilgan",
        "status_cancelled": "🚫 Bekor qilingan",
        "btn_cancel_booking": "🚫 Bekor qilish #{id}",
        "my_cancelled": "🚫 Bron #{id} bekor qilindi.",
        "notif_confirmed": "✅ <b>Bron #{id} tasdiqlandi!</b>\n\n🛏 {room}\n📅 {ci} → {co}\n💰 {total}\n\nSizni kutib qolamiz! 🏨✨",
        "notif_rejected": "😔 Afsuski, #{id} bron tasdiqlanmadi. Boshqa sana yoki xona uchun biz bilan bog'laning: {phone}",
        "notif_cancelled": "🚫 #{id} bron mehmonxona tomonidan bekor qilindi. Aloqa: {phone}",
        "expired": "⌛ Sessiya tugagan. Iltimos, qaytadan boshlang.",
    },
    "en": {
        "welcome": "✨ Welcome to <b>Art Travel Hotel</b>, <b>{name}</b>!\n\nA refined stay in Tashkent. Book your room in a few seconds 👇",
        "menu_hint": "Choose a section 👇",
        "lang_changed": "✅ Language changed: English 🇬🇧",
        "m_book": "🛎 Book a room",
        "m_rooms": "🛏 Rooms & prices",
        "m_about": "🏨 About the hotel",
        "m_contact": "📍 Contacts & address",
        "m_my": "📋 My bookings",
        "m_lang": "🌐 Language",
        "rooms_title": "🛏 <b>Rooms & prices</b>\nPrices are per night:",
        "per_night": "/ night",
        "nights": "{n} night(s)",
        "cur": "UZS",
        "btn_book_now": "🛎 Book now",
        "about": (
            "🏨 <b>Art Travel Hotel</b> — Tashkent\n\n"
            "A cozy modern-style hotel on the border of the Yakkasaroy and Mirobod districts, "
            "close to the city centre.\n\n"
            "<b>Amenities:</b>\n"
            "📶 Free Wi-Fi\n"
            "🍳 Restaurant and breakfast (depending on the rate)\n"
            "🏊 Indoor pool\n"
            "🧖 Sauna\n"
            "🛎 24/7 reception\n"
            "🚗 Transfer (on request)\n"
            "🅿️ Parking\n"
            "🧺 Laundry service\n"
            "🧳 Luggage storage\n"
            "👨‍👩‍👧 Family rooms\n"
            "🚭 Non-smoking rooms\n"
            "🐾 Pets are not allowed\n\n"
            "🕑 Check-in: from <b>{ci}</b>\n"
            "🕛 Check-out: until <b>{co}</b>\n\n"
            "<b>Nearby:</b>\n"
            "🌳 Seattle Peace Park — 1.1 km\n"
            "🎨 Museum of Applied Art — 1.8 km\n"
            "🛍 NEXT Mall — 2.3 km\n"
            "🎭 Navoi Theatre — 2.7 km\n"
            "🏛 Independence Square — 3.0 km\n"
            "🎡 Magic City — 3.1 km"
        ),
        "contact": "📍 <b>Address:</b> {address}\n\n📞 {p1}\n📞 {p2}\n✉️ {email}\n🕐 Open 24/7",
        "btn_map": "🗺 Open on map",
        "btn_site": "🌐 Website",
        "btn_tg": "✈️ Contact via Telegram",
        "ask_in": "📅 <b>Select your check-in date</b>",
        "ask_out": "📅 <b>Select your check-out date</b>\nCheck-in: <b>{ci}</b>",
        "ask_guests": "👥 <b>How many guests?</b>\n📅 {ci} → {co} · {nights}",
        "group_hint": "👨‍👩‍👧‍👦 For a larger group, please call us: {phone}",
        "rooms_header": "🛏 <b>Available rooms</b>\n📅 {ci} → {co} · {nights} · 👥 {g}\n",
        "last_room": "⚡️ Last room left!",
        "no_rooms": "😔 Sorry, there are no free rooms for {g} guest(s) on the selected dates. Please try other dates.",
        "btn_other_dates": "📅 Other dates",
        "btn_cancel": "✖️ Cancel",
        "chosen": "✅ Selected: <b>{room}</b>\n📅 {ci} → {co} · {nights}\n💰 {total}",
        "ask_name": "👤 <b>Please enter your full name:</b>",
        "bad_name": "❗️ Please enter your name (2–60 characters).",
        "ask_phone": "📞 <b>Your phone number:</b>\nSend it with the button below or type it (e.g. +998901234567).",
        "btn_phone": "📱 Share my number",
        "bad_phone": "❗️ Invalid number. Example: +998901234567",
        "ask_comment": "💬 <b>Any special requests?</b>\n(late arrival, baby cot, transfer…)\nType it or skip.",
        "btn_skip": "⏭ Skip",
        "no_comment": "—",
        "summary": "🧾 <b>Please confirm your booking</b>\n\n👤 {name}\n📞 {phone}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g}\n💬 {comment}\n\n💰 <b>Total: {total}</b>\n<i>The administrator will clarify payment details.</i>",
        "btn_confirm": "✅ Confirm",
        "booked_ok": "🎉 <b>Your request has been received!</b>\n\n🆔 Booking number: <b>#{id}</b>\nThe administrator will confirm it shortly and contact you. You will get the result here. 🔔",
        "slot_taken": "😔 Sorry, this room has just been taken. Please try again.",
        "cancelled": "❌ Cancelled.",
        "past_date": "⚠️ This date is in the past.",
        "my_empty": "📋 You have no bookings yet.",
        "my_title": "📋 <b>Your bookings</b>",
        "my_item": "🆔 <b>#{id}</b> · {status}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g} · 💰 {total}",
        "status_pending": "⏳ Pending",
        "status_confirmed": "✅ Confirmed",
        "status_rejected": "❌ Declined",
        "status_cancelled": "🚫 Cancelled",
        "btn_cancel_booking": "🚫 Cancel #{id}",
        "my_cancelled": "🚫 Booking #{id} has been cancelled.",
        "notif_confirmed": "✅ <b>Booking #{id} confirmed!</b>\n\n🛏 {room}\n📅 {ci} → {co}\n💰 {total}\n\nWe look forward to welcoming you! 🏨✨",
        "notif_rejected": "😔 Unfortunately booking #{id} could not be confirmed. Contact us for other dates or rooms: {phone}",
        "notif_cancelled": "🚫 Booking #{id} was cancelled by the hotel. Contact: {phone}",
        "expired": "⌛ Session expired. Please start again.",
    },
    "ru": {
        "welcome": "✨ Добро пожаловать в <b>Art Travel Hotel</b>, <b>{name}</b>!\n\nЭлегантный отдых в Ташкенте. Забронируйте номер за несколько секунд 👇",
        "menu_hint": "Выберите нужный раздел 👇",
        "lang_changed": "✅ Язык изменён: Русский 🇷🇺",
        "m_book": "🛎 Забронировать номер",
        "m_rooms": "🛏 Номера и цены",
        "m_about": "🏨 Об отеле",
        "m_contact": "📍 Контакты и адрес",
        "m_my": "📋 Мои брони",
        "m_lang": "🌐 Язык",
        "rooms_title": "🛏 <b>Номера и цены</b>\nЦены указаны за одну ночь:",
        "per_night": "/ ночь",
        "nights": "{n} ноч.",
        "cur": "сум",
        "btn_book_now": "🛎 Забронировать",
        "about": (
            "🏨 <b>Art Travel Hotel</b> — Ташкент\n\n"
            "Уютный отель в современном стиле на границе Яккасарайского и Мирабадского районов, "
            "недалеко от центра города.\n\n"
            "<b>Удобства:</b>\n"
            "📶 Бесплатный Wi-Fi\n"
            "🍳 Ресторан и завтрак (в зависимости от тарифа)\n"
            "🏊 Крытый бассейн\n"
            "🧖 Сауна\n"
            "🛎 Круглосуточная стойка регистрации\n"
            "🚗 Трансфер (по запросу)\n"
            "🅿️ Парковка\n"
            "🧺 Прачечная\n"
            "🧳 Хранение багажа\n"
            "👨‍👩‍👧 Семейные номера\n"
            "🚭 Курение в номерах запрещено\n"
            "🐾 Размещение с животными не допускается\n\n"
            "🕑 Заезд (check-in): с <b>{ci}</b>\n"
            "🕛 Выезд (check-out): до <b>{co}</b>\n\n"
            "<b>Рядом:</b>\n"
            "🌳 Seattle Peace Park — 1,1 км\n"
            "🎨 Музей прикладного искусства — 1,8 км\n"
            "🛍 NEXT Mall — 2,3 км\n"
            "🎭 Театр Навои — 2,7 км\n"
            "🏛 Площадь Независимости — 3,0 км\n"
            "🎡 Magic City — 3,1 км"
        ),
        "contact": "📍 <b>Адрес:</b> {address}\n\n📞 {p1}\n📞 {p2}\n✉️ {email}\n🕐 Круглосуточно, 24/7",
        "btn_map": "🗺 Открыть на карте",
        "btn_site": "🌐 Сайт",
        "btn_tg": "✈️ Связаться в Telegram",
        "ask_in": "📅 <b>Выберите дату заезда</b> (check-in)",
        "ask_out": "📅 <b>Выберите дату выезда</b> (check-out)\nЗаезд: <b>{ci}</b>",
        "ask_guests": "👥 <b>Сколько будет гостей?</b>\n📅 {ci} → {co} · {nights}",
        "group_hint": "👨‍👩‍👧‍👦 Для большой группы позвоните нам: {phone}",
        "rooms_header": "🛏 <b>Свободные номера</b>\n📅 {ci} → {co} · {nights} · 👥 {g}\n",
        "last_room": "⚡️ Остался последний номер!",
        "no_rooms": "😔 К сожалению, на выбранные даты нет свободных номеров для {g} гост. Попробуйте другие даты.",
        "btn_other_dates": "📅 Другие даты",
        "btn_cancel": "✖️ Отмена",
        "chosen": "✅ Выбрано: <b>{room}</b>\n📅 {ci} → {co} · {nights}\n💰 {total}",
        "ask_name": "👤 <b>Введите имя и фамилию:</b>",
        "bad_name": "❗️ Пожалуйста, введите имя (2–60 символов).",
        "ask_phone": "📞 <b>Ваш номер телефона:</b>\nОтправьте кнопкой ниже или напишите (например +998901234567).",
        "btn_phone": "📱 Отправить номер",
        "bad_phone": "❗️ Неверный номер. Пример: +998901234567",
        "ask_comment": "💬 <b>Есть пожелания?</b>\n(поздний заезд, детская кроватка, трансфер…)\nНапишите или пропустите.",
        "btn_skip": "⏭ Пропустить",
        "no_comment": "—",
        "summary": "🧾 <b>Подтвердите бронь</b>\n\n👤 {name}\n📞 {phone}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g}\n💬 {comment}\n\n💰 <b>Итого: {total}</b>\n<i>Детали оплаты уточнит администратор.</i>",
        "btn_confirm": "✅ Подтвердить",
        "booked_ok": "🎉 <b>Ваша заявка принята!</b>\n\n🆔 Номер брони: <b>#{id}</b>\nАдминистратор скоро подтвердит её и свяжется с вами. Результат придёт сюда. 🔔",
        "slot_taken": "😔 К сожалению, этот номер только что заняли. Попробуйте ещё раз.",
        "cancelled": "❌ Отменено.",
        "past_date": "⚠️ Эта дата уже прошла.",
        "my_empty": "📋 У вас пока нет броней.",
        "my_title": "📋 <b>Ваши брони</b>",
        "my_item": "🆔 <b>#{id}</b> · {status}\n🛏 {room}\n📅 {ci} → {co} · {nights}\n👥 {g} · 💰 {total}",
        "status_pending": "⏳ Ожидает",
        "status_confirmed": "✅ Подтверждена",
        "status_rejected": "❌ Отклонена",
        "status_cancelled": "🚫 Отменена",
        "btn_cancel_booking": "🚫 Отменить #{id}",
        "my_cancelled": "🚫 Бронь #{id} отменена.",
        "notif_confirmed": "✅ <b>Бронь #{id} подтверждена!</b>\n\n🛏 {room}\n📅 {ci} → {co}\n💰 {total}\n\nЖдём вас! 🏨✨",
        "notif_rejected": "😔 К сожалению, бронь #{id} не подтверждена. Свяжитесь с нами для других дат или номеров: {phone}",
        "notif_cancelled": "🚫 Бронь #{id} отменена отелем. Связь: {phone}",
        "expired": "⌛ Сессия истекла. Начните заново.",
    },
}

MONTHS = {
    "uz": ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "ru": ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"],
}
WEEKDAYS = {
    "uz": ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"],
    "en": ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"],
    "ru": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
}

# Admin paneli o'zbek tilida
ST_ADMIN = {
    "pending": "⏳ Kutilmoqda",
    "confirmed": "✅ Tasdiqlangan",
    "rejected": "❌ Rad etilgan",
    "cancelled": "🚫 Bekor qilingan",
}
ST_EMOJI = {"pending": "⏳", "confirmed": "✅", "rejected": "❌", "cancelled": "🚫"}

ADMIN_LABEL = "🛠 Admin"
LABEL_ACTION = {ADMIN_LABEL: "admin"}
for _lang, _d in T.items():
    for _key, _act in (("m_book", "book"), ("m_rooms", "rooms"), ("m_about", "about"),
                       ("m_contact", "contact"), ("m_my", "my"), ("m_lang", "lang")):
        LABEL_ACTION[_d[_key]] = _act


def _regex(labels):
    return r"^(?:" + "|".join(re.escape(x) for x in labels) + r")$"


BOOK_LABELS = [l for l, a in LABEL_ACTION.items() if a == "book"]
OTHER_LABELS = [l for l, a in LABEL_ACTION.items() if a != "book"]
SKIP_LABELS = {d["btn_skip"] for d in T.values()}
F_BOOK = filters.Regex(_regex(BOOK_LABELS))
F_OTHER = filters.Regex(_regex(OTHER_LABELS))
F_MENU_ANY = filters.Regex(_regex(list(LABEL_ACTION)))

# Suhbat holatlari
CI, CO, GUESTS, ROOM, NAME, PHONE, COMMENT, CONFIRM = range(8)

HTML = ParseMode.HTML
TZ = timezone(timedelta(hours=5))  # Toshkent (UTC+5)
log = logging.getLogger("art-travel-bot")


# ════════════════════════════════════════════════════════════════
# 🧰  YORDAMCHI FUNKSIYALAR
# ════════════════════════════════════════════════════════════════
def esc(s) -> str:
    return html.escape(str(s or ""))


def today() -> date:
    return datetime.now(TZ).date()


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def fd(d) -> str:
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return d.strftime("%d.%m.%Y")


def money(lang: str, n: int) -> str:
    return f"{int(n):,}".replace(",", " ") + " " + T[lang]["cur"]


def nights_between(ci, co) -> int:
    if isinstance(ci, str):
        ci = date.fromisoformat(ci)
    if isinstance(co, str):
        co = date.fromisoformat(co)
    return (co - ci).days


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


# ════════════════════════════════════════════════════════════════
# 🗄  MA'LUMOTLAR BAZASI (SQLite)
# ════════════════════════════════════════════════════════════════
def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def sql(query, params=(), *, one=False, write=False):
    with closing(_conn()) as c:
        cur = c.execute(query, params)
        if write:
            c.commit()
            return cur.lastrowid
        return cur.fetchone() if one else cur.fetchall()


def init_db():
    with closing(_conn()) as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
                user_id    INTEGER PRIMARY KEY,
                lang       TEXT,
                first_name TEXT,
                username   TEXT,
                joined     TEXT,
                last_seen  TEXT
            );
            CREATE TABLE IF NOT EXISTS rooms(
                code     TEXT PRIMARY KEY,
                area     INTEGER,
                capacity INTEGER,
                price    INTEGER,
                total    INTEGER
            );
            CREATE TABLE IF NOT EXISTS bookings(
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER,
                room_code TEXT,
                check_in  TEXT,
                check_out TEXT,
                guests    INTEGER,
                name      TEXT,
                phone     TEXT,
                comment   TEXT,
                total     INTEGER,
                status    TEXT DEFAULT 'pending',
                created   TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_b_room ON bookings(room_code, status);
            """
        )
        for code, area, cap, price, cnt in ROOM_DEFAULTS:
            c.execute(
                "INSERT OR IGNORE INTO rooms(code, area, capacity, price, total) VALUES (?,?,?,?,?)",
                (code, area, cap, price, cnt),
            )
        c.commit()


def upsert_user(u):
    sql(
        """INSERT INTO users(user_id, first_name, username, joined, last_seen) VALUES (?,?,?,?,?)
           ON CONFLICT(user_id) DO UPDATE SET first_name=excluded.first_name,
           username=excluded.username, last_seen=excluded.last_seen""",
        (u.id, u.first_name or "", u.username or "", now_str(), now_str()),
        write=True,
    )


def get_lang(uid: int):
    r = sql("SELECT lang FROM users WHERE user_id=?", (uid,), one=True)
    return r["lang"] if r and r["lang"] in T else None


def set_lang(uid: int, lang: str):
    sql("UPDATE users SET lang=? WHERE user_id=?", (lang, uid), write=True)


def all_rooms():
    return sql("SELECT * FROM rooms ORDER BY rowid")


def free_rooms(code: str, ci: date, co: date) -> int:
    """Berilgan sanalarda shu turdagi nechta xona bo'sh (eng band kecha bo'yicha)."""
    room = sql("SELECT total FROM rooms WHERE code=?", (code,), one=True)
    if not room:
        return 0
    rows = sql(
        """SELECT check_in, check_out FROM bookings
           WHERE room_code=? AND status IN ('pending','confirmed')
           AND check_in < ? AND check_out > ?""",
        (code, co.isoformat(), ci.isoformat()),
    )
    spans = [(date.fromisoformat(r["check_in"]), date.fromisoformat(r["check_out"])) for r in rows]
    worst, d = 0, ci
    while d < co:
        worst = max(worst, sum(1 for a, b in spans if a <= d < b))
        d += timedelta(days=1)
    return max(room["total"] - worst, 0)


def get_booking(bid: int):
    return sql(
        """SELECT b.*, u.username AS username, u.lang AS ulang
           FROM bookings b LEFT JOIN users u ON u.user_id = b.user_id WHERE b.id=?""",
        (bid,),
        one=True,
    )


# ════════════════════════════════════════════════════════════════
# ⌨️  KLAVIATURALAR
# ════════════════════════════════════════════════════════════════
def lang_kb():
    return InlineKeyboardMarkup(
        [[
            InlineKeyboardButton("🇺🇿 O'zbekcha", callback_data="lang:uz"),
            InlineKeyboardButton("🇬🇧 English", callback_data="lang:en"),
            InlineKeyboardButton("🇷🇺 Русский", callback_data="lang:ru"),
        ]]
    )


def main_kb(lang: str, uid: int):
    L = T[lang]
    rows = [
        [L["m_book"]],
        [L["m_rooms"], L["m_about"]],
        [L["m_contact"], L["m_my"]],
        [L["m_lang"]],
    ]
    if is_admin(uid):
        rows.append([ADMIN_LABEL])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def calendar_kb(lang, purpose, year, month, lo: date, hi: date):
    rows = [[InlineKeyboardButton(f"📅 {MONTHS[lang][month - 1]} {year}", callback_data="noop")]]
    rows.append([InlineKeyboardButton(w, callback_data="noop") for w in WEEKDAYS[lang]])
    for week in calendar.monthcalendar(year, month):
        row = []
        for day in week:
            if not day:
                row.append(InlineKeyboardButton(" ", callback_data="noop"))
                continue
            d = date(year, month, day)
            if lo <= d <= hi:
                row.append(InlineKeyboardButton(str(day), callback_data=f"cal:{purpose}:{d.isoformat()}"))
            else:
                row.append(InlineKeyboardButton("·", callback_data="noop"))
        rows.append(row)
    prev_ok = (year, month) > (lo.year, lo.month)
    next_ok = (year, month) < (hi.year, hi.month)
    py, pm = (year, month - 1) if month > 1 else (year - 1, 12)
    ny, nm = (year, month + 1) if month < 12 else (year + 1, 1)
    rows.append([
        InlineKeyboardButton("◀️" if prev_ok else " ", callback_data=f"nav:{purpose}:{py}-{pm:02d}" if prev_ok else "noop"),
        InlineKeyboardButton(T[lang]["btn_cancel"], callback_data="bk:cancel"),
        InlineKeyboardButton("▶️" if next_ok else " ", callback_data=f"nav:{purpose}:{ny}-{nm:02d}" if next_ok else "noop"),
    ])
    return InlineKeyboardMarkup(rows)


def in_bounds():
    t0 = today()
    return t0, t0 + timedelta(days=MAX_AHEAD_DAYS)


def out_bounds(ci: date):
    return ci + timedelta(days=1), ci + timedelta(days=MAX_NIGHTS)


# ════════════════════════════════════════════════════════════════
# 🏠  START / TIL / MENYU
# ════════════════════════════════════════════════════════════════
async def need_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    upsert_user(u)
    lang = get_lang(u.id)
    if lang:
        return lang
    await ctx.bot.send_message(update.effective_chat.id, CHOOSE_LANG, reply_markup=lang_kb())
    return None


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    upsert_user(u)
    ctx.user_data.pop("await", None)
    lang = get_lang(u.id)
    if not lang:
        await update.message.reply_text(CHOOSE_LANG, reply_markup=lang_kb())
        return
    await update.message.reply_text(
        T[lang]["welcome"].format(name=esc(u.first_name)),
        parse_mode=HTML,
        reply_markup=main_kb(lang, u.id),
    )


async def cmd_myid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"🆔 Sizning Telegram ID: <code>{update.effective_user.id}</code>", parse_mode=HTML)


async def show_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(CHOOSE_LANG, reply_markup=lang_kb())


async def cb_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    await cq.answer()
    lang = cq.data.split(":")[1]
    if lang not in T:
        return
    u = cq.from_user
    upsert_user(u)
    first = get_lang(u.id) is None
    set_lang(u.id, lang)
    try:
        await cq.message.delete()
    except TelegramError:
        pass
    text = T[lang]["welcome"].format(name=esc(u.first_name)) if first else T[lang]["lang_changed"]
    await ctx.bot.send_message(cq.message.chat_id, text, parse_mode=HTML, reply_markup=main_kb(lang, u.id))


async def route_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    action = LABEL_ACTION.get((update.message.text or "").strip())
    ctx.user_data.pop("await", None)
    fn = {
        "rooms": show_rooms,
        "about": show_about,
        "contact": show_contact,
        "my": show_my,
        "lang": show_lang,
        "admin": cmd_admin,
    }.get(action)
    if fn:
        await fn(update, ctx)
    return ConversationHandler.END


async def cb_noop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()


async def cb_stale(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id) or "uz"
    await update.callback_query.answer(T[lang]["expired"], show_alert=True)


# ════════════════════════════════════════════════════════════════
# ℹ️  XONALAR / MEHMONXONA / ALOQA
# ════════════════════════════════════════════════════════════════
def room_card(lang: str, r) -> str:
    code = r["code"]
    return (
        f"{ROOM_EMOJI[code]} <b>{ROOM_NAMES[code]}</b> · {r['area']} m² · 👥 {r['capacity']}\n"
        f"💰 {money(lang, r['price'])} {T[lang]['per_night']}\n"
        f"<i>{ROOM_DESC[code][lang]}</i>"
    )


async def show_rooms(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = await need_lang(update, ctx)
    if not lang:
        return
    parts = [T[lang]["rooms_title"]] + [room_card(lang, r) for r in all_rooms()]
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(T[lang]["btn_book_now"], callback_data="bk:new")]])
    await update.effective_message.reply_text("\n\n".join(parts), parse_mode=HTML, reply_markup=kb)


async def show_about(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = await need_lang(update, ctx)
    if not lang:
        return
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(T[lang]["btn_book_now"], callback_data="bk:new")]])
    await update.effective_message.reply_text(
        T[lang]["about"].format(ci=HOTEL["check_in"], co=HOTEL["check_out"]), parse_mode=HTML, reply_markup=kb
    )


async def show_contact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = await need_lang(update, ctx)
    if not lang:
        return
    text = T[lang]["contact"].format(
        address=esc(HOTEL["address"]), p1=HOTEL["phone1"], p2=HOTEL["phone2"], email=esc(HOTEL["email"])
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(T[lang]["btn_tg"], url=f"https://t.me/{HOTEL['telegram']}")],
        [InlineKeyboardButton(T[lang]["btn_map"], url=HOTEL["map"])],
        [InlineKeyboardButton(T[lang]["btn_site"], url=HOTEL["site"])],
    ])
    # Lokatsiyani chatga xarita (pin) ko'rinishida yuborish
    try:
        await update.effective_message.reply_location(latitude=HOTEL["lat"], longitude=HOTEL["lon"])
    except TelegramError as e:
        logging.warning("send location failed: %s", e)
    await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)


# ════════════════════════════════════════════════════════════════
# 🛎  BRON QILISH (suhbat)
# ════════════════════════════════════════════════════════════════
async def book_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = await need_lang(update, ctx)
    if not lang:
        return ConversationHandler.END
    if update.callback_query:
        await update.callback_query.answer()
    ctx.user_data["bk"] = {}
    lo, hi = in_bounds()
    await ctx.bot.send_message(
        update.effective_chat.id,
        T[lang]["ask_in"],
        parse_mode=HTML,
        reply_markup=calendar_kb(lang, "in", lo.year, lo.month, lo, hi),
    )
    return CI


async def cal_nav(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    await cq.answer()
    lang = get_lang(cq.from_user.id) or "uz"
    _, purpose, ym = cq.data.split(":")
    y, m = map(int, ym.split("-"))
    if purpose == "in":
        lo, hi = in_bounds()
        state = CI
    else:
        ci = ctx.user_data.get("bk", {}).get("ci")
        if not ci:
            await cq.edit_message_text(T[lang]["expired"])
            return ConversationHandler.END
        lo, hi = out_bounds(ci)
        state = CO
    try:
        await cq.edit_message_reply_markup(reply_markup=calendar_kb(lang, purpose, y, m, lo, hi))
    except BadRequest:
        pass
    return state


async def pick_in(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    lang = get_lang(cq.from_user.id) or "uz"
    d = date.fromisoformat(cq.data.split(":")[2])
    if d < today():
        await cq.answer(T[lang]["past_date"], show_alert=True)
        return CI
    await cq.answer()
    ctx.user_data["bk"] = {"ci": d}
    lo, hi = out_bounds(d)
    await cq.edit_message_text(
        T[lang]["ask_out"].format(ci=fd(d)),
        parse_mode=HTML,
        reply_markup=calendar_kb(lang, "out", lo.year, lo.month, lo, hi),
    )
    return CO


async def pick_out(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    lang = get_lang(cq.from_user.id) or "uz"
    bk = ctx.user_data.get("bk", {})
    ci = bk.get("ci")
    if not ci:
        await cq.answer(T[lang]["expired"], show_alert=True)
        return ConversationHandler.END
    d = date.fromisoformat(cq.data.split(":")[2])
    lo, hi = out_bounds(ci)
    if not lo <= d <= hi:
        await cq.answer()
        return CO
    await cq.answer()
    bk["co"] = d
    n = nights_between(ci, d)
    max_cap = max(r["capacity"] for r in all_rooms())
    nums = [InlineKeyboardButton(f"👤 {i}", callback_data=f"g:{i}") for i in range(1, max_cap + 1)]
    rows = [nums[i:i + 4] for i in range(0, len(nums), 4)]
    rows.append([InlineKeyboardButton(T[lang]["btn_cancel"], callback_data="bk:cancel")])
    text = (
        T[lang]["ask_guests"].format(ci=fd(ci), co=fd(d), nights=T[lang]["nights"].format(n=n))
        + "\n\n"
        + T[lang]["group_hint"].format(phone=HOTEL["phone1"])
    )
    await cq.edit_message_text(text, parse_mode=HTML, reply_markup=InlineKeyboardMarkup(rows))
    return GUESTS


async def pick_guests(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    await cq.answer()
    lang = get_lang(cq.from_user.id) or "uz"
    L = T[lang]
    bk = ctx.user_data.get("bk", {})
    if "ci" not in bk or "co" not in bk:
        await cq.edit_message_text(L["expired"])
        return ConversationHandler.END
    g = int(cq.data.split(":")[1])
    bk["guests"] = g
    ci, co = bk["ci"], bk["co"]
    n = nights_between(ci, co)
    cards, buttons = [], []
    for r in all_rooms():
        if r["capacity"] < g:
            continue
        free = free_rooms(r["code"], ci, co)
        if free < 1:
            continue
        total = r["price"] * n
        card = (
            f"{ROOM_EMOJI[r['code']]} <b>{ROOM_NAMES[r['code']]}</b> · {r['area']} m² · 👥 {r['capacity']}\n"
            f"💰 {money(lang, r['price'])} {L['per_night']} → <b>{money(lang, total)}</b>\n"
            f"<i>{ROOM_DESC[r['code']][lang]}</i>"
        )
        if free == 1:
            card += f"\n{L['last_room']}"
        cards.append(card)
        buttons.append([InlineKeyboardButton(
            f"{ROOM_EMOJI[r['code']]} {ROOM_NAMES[r['code']]} — {money(lang, total)}", callback_data=f"rm:{r['code']}"
        )])
    nights_txt = L["nights"].format(n=n)
    if not cards:
        buttons = [[InlineKeyboardButton(L["btn_other_dates"], callback_data="bk:redo")],
                   [InlineKeyboardButton(L["btn_cancel"], callback_data="bk:cancel")]]
        await cq.edit_message_text(L["no_rooms"].format(g=g), reply_markup=InlineKeyboardMarkup(buttons))
        return ROOM
    buttons.append([InlineKeyboardButton(L["btn_other_dates"], callback_data="bk:redo")])
    buttons.append([InlineKeyboardButton(L["btn_cancel"], callback_data="bk:cancel")])
    text = L["rooms_header"].format(ci=fd(ci), co=fd(co), nights=nights_txt, g=g) + "\n" + "\n\n".join(cards)
    await cq.edit_message_text(text, parse_mode=HTML, reply_markup=InlineKeyboardMarkup(buttons))
    return ROOM


async def redo_dates(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    await cq.answer()
    lang = get_lang(cq.from_user.id) or "uz"
    ctx.user_data["bk"] = {}
    lo, hi = in_bounds()
    await cq.edit_message_text(
        T[lang]["ask_in"], parse_mode=HTML, reply_markup=calendar_kb(lang, "in", lo.year, lo.month, lo, hi)
    )
    return CI


async def pick_room(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    lang = get_lang(cq.from_user.id) or "uz"
    L = T[lang]
    bk = ctx.user_data.get("bk", {})
    code = cq.data.split(":")[1]
    room = sql("SELECT * FROM rooms WHERE code=?", (code,), one=True)
    if not room or "ci" not in bk or "co" not in bk:
        await cq.answer(L["expired"], show_alert=True)
        return ConversationHandler.END
    ci, co = bk["ci"], bk["co"]
    if free_rooms(code, ci, co) < 1:
        await cq.answer(L["slot_taken"], show_alert=True)
        return ROOM
    await cq.answer()
    n = nights_between(ci, co)
    bk["room"] = code
    bk["total"] = room["price"] * n
    await cq.edit_message_text(
        L["chosen"].format(
            room=ROOM_NAMES[code], ci=fd(ci), co=fd(co), nights=L["nights"].format(n=n), total=money(lang, bk["total"])
        ),
        parse_mode=HTML,
    )
    name = cq.from_user.full_name or ""
    kb = ReplyKeyboardMarkup([[KeyboardButton(name)]], resize_keyboard=True, one_time_keyboard=True) if name else None
    await ctx.bot.send_message(cq.message.chat_id, L["ask_name"], parse_mode=HTML, reply_markup=kb)
    return NAME


async def get_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id) or "uz"
    L = T[lang]
    name = (update.message.text or "").strip()
    if not 2 <= len(name) <= 60:
        await update.message.reply_text(L["bad_name"])
        return NAME
    ctx.user_data.setdefault("bk", {})["name"] = name
    kb = ReplyKeyboardMarkup([[KeyboardButton(L["btn_phone"], request_contact=True)]], resize_keyboard=True, one_time_keyboard=True)
    await update.message.reply_text(L["ask_phone"], parse_mode=HTML, reply_markup=kb)
    return PHONE


async def get_phone(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id) or "uz"
    L = T[lang]
    m = update.message
    raw = m.contact.phone_number if m.contact else (m.text or "")
    digits = re.sub(r"\D", "", raw)
    if not 9 <= len(digits) <= 15:
        await m.reply_text(L["bad_phone"])
        return PHONE
    phone = "+998" + digits if len(digits) == 9 else "+" + digits
    ctx.user_data.setdefault("bk", {})["phone"] = phone
    kb = ReplyKeyboardMarkup([[L["btn_skip"]]], resize_keyboard=True, one_time_keyboard=True)
    await m.reply_text(L["ask_comment"], parse_mode=HTML, reply_markup=kb)
    return COMMENT


async def get_comment(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id) or "uz"
    L = T[lang]
    bk = ctx.user_data.get("bk", {})
    text = (update.message.text or "").strip()
    bk["comment"] = "" if text in SKIP_LABELS else text[:300]
    try:
        tmp = await update.message.reply_text("⏳", reply_markup=ReplyKeyboardRemove())
        await tmp.delete()
    except TelegramError:
        pass
    if not all(k in bk for k in ("ci", "co", "room", "name", "phone", "guests")):
        await update.message.reply_text(L["expired"], reply_markup=main_kb(lang, update.effective_user.id))
        return ConversationHandler.END
    n = nights_between(bk["ci"], bk["co"])
    summary = L["summary"].format(
        name=esc(bk["name"]), phone=esc(bk["phone"]), room=ROOM_NAMES[bk["room"]],
        ci=fd(bk["ci"]), co=fd(bk["co"]), nights=L["nights"].format(n=n), g=bk["guests"],
        comment=esc(bk["comment"]) or L["no_comment"], total=money(lang, bk["total"]),
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(L["btn_confirm"], callback_data="bk:ok")],
        [InlineKeyboardButton(L["btn_cancel"], callback_data="bk:cancel")],
    ])
    await update.message.reply_text(summary, parse_mode=HTML, reply_markup=kb)
    return CONFIRM


async def confirm_booking(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    u = cq.from_user
    lang = get_lang(u.id) or "uz"
    L = T[lang]
    bk = ctx.user_data.get("bk", {})
    if not all(k in bk for k in ("ci", "co", "room", "name", "phone", "guests")):
        await cq.answer(L["expired"], show_alert=True)
        return ConversationHandler.END
    ci, co, code = bk["ci"], bk["co"], bk["room"]
    room = sql("SELECT * FROM rooms WHERE code=?", (code,), one=True)
    if free_rooms(code, ci, co) < 1:
        await cq.answer()
        await cq.edit_message_text(L["slot_taken"])
        await ctx.bot.send_message(cq.message.chat_id, L["menu_hint"], reply_markup=main_kb(lang, u.id))
        ctx.user_data.pop("bk", None)
        return ConversationHandler.END
    total = room["price"] * nights_between(ci, co)
    bid = sql(
        """INSERT INTO bookings(user_id, room_code, check_in, check_out, guests, name, phone, comment, total, status, created)
           VALUES (?,?,?,?,?,?,?,?,?,'pending',?)""",
        (u.id, code, ci.isoformat(), co.isoformat(), bk["guests"], bk["name"], bk["phone"], bk.get("comment", ""), total, now_str()),
        write=True,
    )
    await cq.answer("✅")
    await cq.edit_message_text(L["booked_ok"].format(id=bid), parse_mode=HTML)
    await ctx.bot.send_message(cq.message.chat_id, L["menu_hint"], reply_markup=main_kb(lang, u.id))
    ctx.user_data.pop("bk", None)
    await notify_admins_new(ctx, bid)
    return ConversationHandler.END


async def cancel_booking_flow(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    lang = get_lang(u.id) or "uz"
    ctx.user_data.pop("bk", None)
    if update.callback_query:
        await update.callback_query.answer()
        try:
            await update.callback_query.edit_message_text(T[lang]["cancelled"])
        except TelegramError:
            pass
        chat_id = update.callback_query.message.chat_id
    else:
        chat_id = update.effective_chat.id
        await ctx.bot.send_message(chat_id, T[lang]["cancelled"], reply_markup=ReplyKeyboardRemove())
    await ctx.bot.send_message(chat_id, T[lang]["menu_hint"], reply_markup=main_kb(lang, u.id))
    return ConversationHandler.END


async def start_in_flow(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.pop("bk", None)
    await cmd_start(update, ctx)
    return ConversationHandler.END


# ════════════════════════════════════════════════════════════════
# 📋  MENING BRONLARIM
# ════════════════════════════════════════════════════════════════
def render_my(uid: int, lang: str):
    L = T[lang]
    rows = sql("SELECT * FROM bookings WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,))
    if not rows:
        return L["my_empty"], None
    parts, kb = [L["my_title"]], []
    t0 = today().isoformat()
    for b in rows:
        n = nights_between(b["check_in"], b["check_out"])
        parts.append(L["my_item"].format(
            id=b["id"], status=L["status_" + b["status"]], room=ROOM_NAMES.get(b["room_code"], b["room_code"]),
            ci=fd(b["check_in"]), co=fd(b["check_out"]), nights=L["nights"].format(n=n),
            g=b["guests"], total=money(lang, b["total"]),
        ))
        if b["status"] in ("pending", "confirmed") and b["check_in"] >= t0:
            kb.append([InlineKeyboardButton(L["btn_cancel_booking"].format(id=b["id"]), callback_data=f"my:c:{b['id']}")])
    return "\n\n".join(parts), (InlineKeyboardMarkup(kb) if kb else None)


async def show_my(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    lang = await need_lang(update, ctx)
    if not lang:
        return
    text, kb = render_my(update.effective_user.id, lang)
    await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=kb)


async def cb_my(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    u = cq.from_user
    lang = get_lang(u.id) or "uz"
    bid = int(cq.data.split(":")[2])
    b = sql("SELECT * FROM bookings WHERE id=? AND user_id=?", (bid, u.id), one=True)
    if not b or b["status"] not in ("pending", "confirmed"):
        await cq.answer(T[lang]["expired"], show_alert=True)
        return
    sql("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,), write=True)
    await cq.answer(T[lang]["my_cancelled"].format(id=bid).replace("<b>", "").replace("</b>", ""), show_alert=True)
    text, kb = render_my(u.id, lang)
    try:
        await cq.edit_message_text(text, parse_mode=HTML, reply_markup=kb)
    except BadRequest:
        pass
    for aid in ADMIN_IDS:
        try:
            await ctx.bot.send_message(aid, f"🚫 <b>Mehmon bronni bekor qildi</b>\n\n{admin_card(get_booking(bid))}", parse_mode=HTML)
        except TelegramError:
            pass


# ════════════════════════════════════════════════════════════════
# 🛠  ADMIN PANEL (o'zbek tilida)
# ════════════════════════════════════════════════════════════════
def admin_card(b) -> str:
    n = nights_between(b["check_in"], b["check_out"])
    uname = f" (@{esc(b['username'])})" if b["username"] else ""
    comment = f"\n💬 {esc(b['comment'])}" if b["comment"] else ""
    return (
        f"🆔 <b>#{b['id']}</b> · {ST_ADMIN[b['status']]}\n"
        f"👤 <a href=\"tg://user?id={b['user_id']}\">{esc(b['name'])}</a>{uname}\n"
        f"📞 {esc(b['phone'])}\n"
        f"🛏 {ROOM_NAMES.get(b['room_code'], b['room_code'])}\n"
        f"📅 {fd(b['check_in'])} → {fd(b['check_out'])} ({n} kecha)\n"
        f"👥 {b['guests']} mehmon\n"
        f"💰 {int(b['total']):,}".replace(",", " ") + f" so'm{comment}\n"
        f"🕒 {b['created']}"
    )


def admin_booking_kb(b):
    st = b["status"]
    if st == "pending":
        return InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"ad:st:{b['id']}:confirmed"),
            InlineKeyboardButton("❌ Rad etish", callback_data=f"ad:st:{b['id']}:rejected"),
        ]])
    if st == "confirmed":
        return InlineKeyboardMarkup([[InlineKeyboardButton("🚫 Bekor qilish", callback_data=f"ad:st:{b['id']}:cancelled")]])
    return None


async def notify_admins_new(ctx: ContextTypes.DEFAULT_TYPE, bid: int):
    b = get_booking(bid)
    for aid in ADMIN_IDS:
        try:
            await ctx.bot.send_message(
                aid, f"🆕 <b>Yangi bron so'rovi!</b>\n\n{admin_card(b)}", parse_mode=HTML, reply_markup=admin_booking_kb(b)
            )
        except TelegramError as e:
            log.warning("Admin %s ga xabar bormadi: %s", aid, e)


def panel_kb():
    pending = sql("SELECT COUNT(*) AS c FROM bookings WHERE status='pending'", one=True)["c"]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🆕 Kutilayotgan ({pending})", callback_data="ad:pend"),
         InlineKeyboardButton("📅 Bugun", callback_data="ad:today")],
        [InlineKeyboardButton("📋 So'nggi bronlar", callback_data="ad:recent"),
         InlineKeyboardButton("🛏 Xonalar va narxlar", callback_data="ad:rooms")],
        [InlineKeyboardButton("📊 Statistika", callback_data="ad:stats"),
         InlineKeyboardButton("📢 E'lon yuborish", callback_data="ad:bc")],
        [InlineKeyboardButton("📤 CSV eksport", callback_data="ad:csv")],
    ])


PANEL_TEXT = "🛠 <b>Admin panel — Art Travel Hotel</b>\nKerakli bo'limni tanlang 👇"


async def reply_or_edit(update: Update, text: str, kb=None):
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)
        except BadRequest:
            pass
    else:
        await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("⛔️ Bu bo'lim faqat administratorlar uchun.\nID ni bilish uchun: /myid")
        return
    await reply_or_edit(update, PANEL_TEXT, panel_kb())


def rooms_admin_view():
    lines = ["🛏 <b>Xonalar va narxlar</b>\n"]
    kb = []
    for r in all_rooms():
        lines.append(
            f"{ROOM_EMOJI[r['code']]} <b>{ROOM_NAMES[r['code']]}</b> — 💰 {int(r['price']):,}".replace(",", " ")
            + f" so'm · 🔢 {r['total']} ta · 👥 {r['capacity']}"
        )
        kb.append([InlineKeyboardButton(f"✏️ {ROOM_NAMES[r['code']]}", callback_data=f"ad:r:{r['code']}")])
    kb.append([InlineKeyboardButton("⬅️ Panel", callback_data="ad:home")])
    return "\n".join(lines), InlineKeyboardMarkup(kb)


def room_admin_view(code: str):
    r = sql("SELECT * FROM rooms WHERE code=?", (code,), one=True)
    text = (
        f"{ROOM_EMOJI[code]} <b>{ROOM_NAMES[code]}</b>\n\n"
        + f"💰 Narx: <b>{int(r['price']):,}".replace(",", " ")
        + f" so'm</b> / kecha\n🔢 Xonalar soni: <b>{r['total']}</b>\n👥 Sig'im: {r['capacity']} · 📐 {r['area']} m²"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 Narxni o'zgartirish", callback_data=f"ad:ep:{code}")],
        [InlineKeyboardButton("🔢 Xonalar sonini o'zgartirish", callback_data=f"ad:ec:{code}")],
        [InlineKeyboardButton("⬅️ Orqaga", callback_data="ad:rooms")],
    ])
    return text, kb


def stats_text() -> str:
    users = sql("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    new7 = sql("SELECT COUNT(*) AS c FROM users WHERE joined >= ?", ((datetime.now(TZ) - timedelta(days=7)).strftime("%Y-%m-%d"),), one=True)["c"]
    by = {r["status"]: r["c"] for r in sql("SELECT status, COUNT(*) AS c FROM bookings GROUP BY status")}
    revenue = sql("SELECT COALESCE(SUM(total),0) AS s FROM bookings WHERE status='confirmed'", one=True)["s"]
    upcoming = sql(
        "SELECT COUNT(*) AS c FROM bookings WHERE status='confirmed' AND check_in >= ?", (today().isoformat(),), one=True
    )["c"]
    total_b = sum(by.values())
    return (
        "📊 <b>Statistika</b>\n\n"
        f"👥 Foydalanuvchilar: <b>{users}</b> (7 kunda +{new7})\n"
        f"🧾 Jami bronlar: <b>{total_b}</b>\n"
        f"   ⏳ Kutilmoqda: {by.get('pending', 0)}\n"
        f"   ✅ Tasdiqlangan: {by.get('confirmed', 0)}\n"
        f"   ❌ Rad etilgan: {by.get('rejected', 0)}\n"
        f"   🚫 Bekor qilingan: {by.get('cancelled', 0)}\n"
        f"📅 Kelgusi tasdiqlangan kelishlar: <b>{upcoming}</b>\n"
        + f"💰 Tasdiqlangan tushum: <b>{int(revenue):,}".replace(",", " ")
        + " so'm</b>"
    )


async def apply_status(ctx: ContextTypes.DEFAULT_TYPE, bid: int, new: str):
    """Holatni o'zgartiradi va mehmonga xabar yuboradi. (booking, o'zgardimi) qaytaradi."""
    b = get_booking(bid)
    if not b:
        return None, False
    allowed = {"pending": {"confirmed", "rejected"}, "confirmed": {"cancelled"}}
    if new not in allowed.get(b["status"], set()):
        return b, False
    sql("UPDATE bookings SET status=? WHERE id=?", (new, bid), write=True)
    b = get_booking(bid)
    lang = b["ulang"] if b["ulang"] in T else "uz"
    L = T[lang]
    n = nights_between(b["check_in"], b["check_out"])
    if new == "confirmed":
        text = L["notif_confirmed"].format(
            id=bid, room=ROOM_NAMES[b["room_code"]], ci=fd(b["check_in"]), co=fd(b["check_out"]), total=money(lang, b["total"])
        )
    elif new == "rejected":
        text = L["notif_rejected"].format(id=bid, phone=HOTEL["phone1"])
    else:
        text = L["notif_cancelled"].format(id=bid, phone=HOTEL["phone1"])
    try:
        await ctx.bot.send_message(b["user_id"], text, parse_mode=HTML)
    except TelegramError as e:
        log.warning("Mehmon %s ga xabar bormadi: %s", b["user_id"], e)
    return b, True


async def cb_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cq = update.callback_query
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔️", show_alert=True)
        return
    p = cq.data.split(":")
    act = p[1]
    chat_id = cq.message.chat_id

    if act == "home":
        await cq.answer()
        ctx.user_data.pop("await", None)
        await reply_or_edit(update, PANEL_TEXT, panel_kb())

    elif act == "pend":
        await cq.answer()
        rows = sql("SELECT id FROM bookings WHERE status='pending' ORDER BY id LIMIT 10")
        if not rows:
            await ctx.bot.send_message(chat_id, "✅ Kutilayotgan bronlar yo'q.")
            return
        for r in rows:
            b = get_booking(r["id"])
            await ctx.bot.send_message(chat_id, admin_card(b), parse_mode=HTML, reply_markup=admin_booking_kb(b))

    elif act == "today":
        await cq.answer()
        t0 = today().isoformat()
        ins = sql("SELECT * FROM bookings WHERE status IN ('pending','confirmed') AND check_in=? ORDER BY id", (t0,))
        outs = sql("SELECT * FROM bookings WHERE status='confirmed' AND check_out=? ORDER BY id", (t0,))
        house = sql(
            "SELECT * FROM bookings WHERE status='confirmed' AND check_in<? AND check_out>? ORDER BY id", (t0, t0)
        )

        def lines(rows, title):
            if not rows:
                return f"{title}: —"
            return title + ":\n" + "\n".join(
                f"• #{b['id']} {esc(b['name'])} · {esc(b['phone'])} · {ROOM_NAMES[b['room_code']]} {ST_EMOJI[b['status']]}" for b in rows
            )

        text = (
            f"📅 <b>Bugun — {fd(t0)}</b>\n\n"
            + lines(ins, "🟢 Bugun keladi") + "\n\n"
            + lines(outs, "🔴 Bugun ketadi") + "\n\n"
            + lines(house, "🏨 Hozir mehmonxonada")
        )
        await ctx.bot.send_message(chat_id, text, parse_mode=HTML)

    elif act == "recent":
        await cq.answer()
        rows = sql("SELECT * FROM bookings ORDER BY id DESC LIMIT 15")
        if not rows:
            await ctx.bot.send_message(chat_id, "📭 Hozircha bronlar yo'q.")
            return
        txt = ["📋 <b>So'nggi bronlar</b>\n"]
        kb, row = [], []
        for b in rows:
            txt.append(f"{ST_EMOJI[b['status']]} #{b['id']} · {esc(b['name'])} · {fd(b['check_in'])}→{fd(b['check_out'])}")
            row.append(InlineKeyboardButton(f"#{b['id']}", callback_data=f"ad:v:{b['id']}"))
            if len(row) == 5:
                kb.append(row)
                row = []
        if row:
            kb.append(row)
        await ctx.bot.send_message(chat_id, "\n".join(txt), parse_mode=HTML, reply_markup=InlineKeyboardMarkup(kb))

    elif act == "v":
        await cq.answer()
        b = get_booking(int(p[2]))
        if b:
            await ctx.bot.send_message(chat_id, admin_card(b), parse_mode=HTML, reply_markup=admin_booking_kb(b))

    elif act == "st":
        bid, new = int(p[2]), p[3]
        b, changed = await apply_status(ctx, bid, new)
        if not b:
            await cq.answer("Topilmadi", show_alert=True)
            return
        await cq.answer("✅ Bajarildi" if changed else "ℹ️ Holat allaqachon o'zgargan", show_alert=not changed)
        try:
            await cq.edit_message_text(admin_card(b), parse_mode=HTML, reply_markup=admin_booking_kb(b))
        except BadRequest:
            pass

    elif act == "rooms":
        await cq.answer()
        ctx.user_data.pop("await", None)
        text, kb = rooms_admin_view()
        await reply_or_edit(update, text, kb)

    elif act == "r":
        await cq.answer()
        text, kb = room_admin_view(p[2])
        await reply_or_edit(update, text, kb)

    elif act in ("ep", "ec"):
        await cq.answer()
        kind = "price" if act == "ep" else "count"
        ctx.user_data["await"] = {"kind": kind, "code": p[2]}
        prompt = (
            "💰 Yangi narxni yuboring (so'mda, bir kecha uchun). Masalan: <code>750000</code>"
            if kind == "price"
            else "🔢 Shu turdagi xonalar sonini yuboring. Masalan: <code>5</code>"
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✖️ Bekor qilish", callback_data=f"ad:r:{p[2]}")]])
        await reply_or_edit(update, prompt, kb)

    elif act == "stats":
        await cq.answer()
        await reply_or_edit(update, stats_text(), InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Panel", callback_data="ad:home")]]))

    elif act == "bc":
        await cq.answer()
        ctx.user_data["await"] = {"kind": "bc"}
        users = sql("SELECT COUNT(*) AS c FROM users", one=True)["c"]
        await reply_or_edit(
            update,
            f"📢 <b>E'lon yuborish</b>\n\nHamma foydalanuvchilarga ({users} ta) yuboriladigan xabarni yuboring. "
            "Matn, rasm yoki video bo'lishi mumkin — aynan shu ko'rinishda ko'chiriladi.",
            InlineKeyboardMarkup([[InlineKeyboardButton("✖️ Bekor qilish", callback_data="ad:home")]]),
        )

    elif act == "bcno":
        await cq.answer("Bekor qilindi")
        ctx.user_data.pop("bc_msg", None)
        await reply_or_edit(update, PANEL_TEXT, panel_kb())

    elif act == "bcgo":
        msg = ctx.user_data.pop("bc_msg", None)
        if not msg:
            await cq.answer("Xabar topilmadi", show_alert=True)
            return
        await cq.answer("Yuborilmoqda…")
        await reply_or_edit(update, "⏳ Yuborilmoqda…")
        ok = blocked = failed = 0
        for r in sql("SELECT user_id FROM users"):
            for attempt in range(2):
                try:
                    await ctx.bot.copy_message(r["user_id"], from_chat_id=msg[0], message_id=msg[1])
                    ok += 1
                    break
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after + 1)
                except Forbidden:
                    blocked += 1
                    break
                except TelegramError:
                    failed += 1
                    break
            await asyncio.sleep(0.05)
        await ctx.bot.send_message(
            chat_id, f"📢 <b>Yakunlandi</b>\n\n✅ Yuborildi: {ok}\n🚫 Bloklagan: {blocked}\n⚠️ Xatolik: {failed}", parse_mode=HTML
        )

    elif act == "csv":
        await cq.answer()
        rows = sql("SELECT * FROM bookings ORDER BY id")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "status", "name", "phone", "room", "check_in", "check_out", "guests", "total_uzs", "comment", "user_id", "created"])
        for b in rows:
            w.writerow([b["id"], b["status"], b["name"], b["phone"], ROOM_NAMES.get(b["room_code"], b["room_code"]),
                        b["check_in"], b["check_out"], b["guests"], b["total"], b["comment"], b["user_id"], b["created"]])
        data = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
        data.name = f"bronlar_{today().isoformat()}.csv"
        await ctx.bot.send_document(chat_id, data, caption=f"📤 Jami {len(rows)} ta bron")


async def admin_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Admin matn yuborganda (narx, son yoki e'lon matni) ishlaydi."""
    u = update.effective_user
    aw = ctx.user_data.get("await")
    if not aw or not u or not is_admin(u.id):
        return
    m = update.effective_message
    if m.text and m.text.strip() in LABEL_ACTION:
        ctx.user_data.pop("await", None)
        return
    kind = aw["kind"]
    if kind in ("price", "count"):
        digits = re.sub(r"\D", "", m.text or "")
        if not digits:
            await m.reply_text("❗️ Faqat son yuboring.")
            return
        val = int(digits)
        if kind == "price" and val <= 0:
            await m.reply_text("❗️ Narx 0 dan katta bo'lishi kerak.")
            return
        if kind == "count" and val > 99:
            await m.reply_text("❗️ Eng ko'pi 99.")
            return
        col = "price" if kind == "price" else "total"
        sql(f"UPDATE rooms SET {col}=? WHERE code=?", (val, aw["code"]), write=True)
        ctx.user_data.pop("await", None)
        await m.reply_text("✅ Saqlandi.")
        text, kb = room_admin_view(aw["code"])
        await m.reply_text(text, parse_mode=HTML, reply_markup=kb)
    elif kind == "bc":
        ctx.user_data.pop("await", None)
        ctx.user_data["bc_msg"] = (m.chat_id, m.message_id)
        users = sql("SELECT COUNT(*) AS c FROM users", one=True)["c"]
        await ctx.bot.copy_message(m.chat_id, from_chat_id=m.chat_id, message_id=m.message_id)
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton(f"✅ Yuborish ({users})", callback_data="ad:bcgo"),
            InlineKeyboardButton("✖️ Bekor", callback_data="ad:bcno"),
        ]])
        await m.reply_text("👆 Xabar shunday ko'rinadi. Hammaga yuborilsinmi?", reply_markup=kb)


# ════════════════════════════════════════════════════════════════
# 🚀  ISHGA TUSHIRISH
# ════════════════════════════════════════════════════════════════
async def on_error(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Xatolik: %s", ctx.error, exc_info=ctx.error)


async def post_init(app: Application):
    cmds = {
        None: [("start", "Start / Restart"), ("book", "Book a room"), ("cancel", "Cancel")],
        "uz": [("start", "Botni boshlash"), ("book", "Xona band qilish"), ("cancel", "Bekor qilish")],
        "ru": [("start", "Запуск"), ("book", "Забронировать номер"), ("cancel", "Отмена")],
    }
    try:
        for code, lst in cmds.items():
            await app.bot.set_my_commands([BotCommand(c, d) for c, d in lst], language_code=code)
    except TelegramError as e:
        log.warning("Buyruqlarni o'rnatib bo'lmadi: %s", e)

    # /admin buyrug'i faqat adminlarning chatida ko'rinadi
    admin_extra = {
        None: [("admin", "Admin panel")],
        "uz": [("admin", "Admin panel")],
        "ru": [("admin", "Админ-панель")],
    }
    for admin_id in ADMIN_IDS:
        for code, lst in cmds.items():
            try:
                await app.bot.set_my_commands(
                    [BotCommand(c, d) for c, d in lst + admin_extra[code]],
                    scope=BotCommandScopeChat(chat_id=admin_id),
                    language_code=code,
                )
            except TelegramError as e:
                log.warning("Admin %s uchun buyruqlarni o'rnatib bo'lmadi: %s", admin_id, e)


async def health_check(request):
    return web.Response(text="Art Travel Hotel bot is alive", status=200)


async def start_web_server():
    app_web = web.Application()
    app_web.router.add_get("/", health_check)
    app_web.router.add_get("/health", health_check)
    runner = web.AppRunner(app_web)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    log.info("Health server port %s da ishga tushdi", port)
    return runner


async def run_bot_and_server(app):
    # Telegram polling va HTTP health server bir vaqtda ishlaydi.
    runner = await start_web_server()
    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
        log.info("Telegram polling ishga tushdi.")
        # Server va botni process to'xtaguncha ishlatib turadi.
        await asyncio.Event().wait()
    finally:
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()
        await runner.cleanup()


def main():
    logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not BOT_TOKEN:
        raise SystemExit("❗ Render Environment Variables ichida BOT_TOKEN kiritilmagan.")
    init_db()
    if not ADMIN_IDS:
        log.warning("ADMIN_IDS bo'sh! Botga /myid yozib ID ni oling va bot.py ga qo'shing.")

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    text_in_flow = filters.TEXT & ~filters.COMMAND & ~F_MENU_ANY
    conv = ConversationHandler(
        entry_points=[
            MessageHandler(F_BOOK, book_start),
            CommandHandler("book", book_start),
            CallbackQueryHandler(book_start, pattern=r"^bk:new$"),
        ],
        states={
            CI: [CallbackQueryHandler(pick_in, pattern=r"^cal:in:"),
                 CallbackQueryHandler(cal_nav, pattern=r"^nav:in:")],
            CO: [CallbackQueryHandler(pick_out, pattern=r"^cal:out:"),
                 CallbackQueryHandler(cal_nav, pattern=r"^nav:out:")],
            GUESTS: [CallbackQueryHandler(pick_guests, pattern=r"^g:\d+$")],
            ROOM: [CallbackQueryHandler(pick_room, pattern=r"^rm:"),
                   CallbackQueryHandler(redo_dates, pattern=r"^bk:redo$")],
            NAME: [MessageHandler(text_in_flow, get_name)],
            PHONE: [MessageHandler(filters.CONTACT | text_in_flow, get_phone)],
            COMMENT: [MessageHandler(text_in_flow, get_comment)],
            CONFIRM: [CallbackQueryHandler(confirm_booking, pattern=r"^bk:ok$")],
        },
        fallbacks=[
            CallbackQueryHandler(cancel_booking_flow, pattern=r"^bk:cancel$"),
            CommandHandler("cancel", cancel_booking_flow),
            CommandHandler("start", start_in_flow),
            MessageHandler(F_OTHER, route_menu),
        ],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("cancel", cancel_booking_flow))
    app.add_handler(CommandHandler("language", show_lang))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(MessageHandler(F_OTHER, route_menu))
    app.add_handler(CallbackQueryHandler(cb_lang, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(cb_my, pattern=r"^my:c:\d+$"))
    app.add_handler(CallbackQueryHandler(cb_admin, pattern=r"^ad:"))
    app.add_handler(CallbackQueryHandler(cb_noop, pattern=r"^noop$"))
    app.add_handler(CallbackQueryHandler(cb_stale, pattern=r"^(cal|nav|g|rm|bk):"))
    app.add_handler(MessageHandler(~filters.COMMAND, admin_input), group=1)
    app.add_error_handler(on_error)

    log.info("🏨 Art Travel Hotel boti ishga tushdi. To'xtatish: Ctrl+C")
    asyncio.run(run_bot_and_server(app))


if __name__ == "__main__":
    main()
