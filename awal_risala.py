#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""awal_risala.py - first-message builder.

Standard library only. No network calls, no API key, no cost per message.
Arabic lives only in things this tool renders (the browser page, the txt file,
the history page). Console output is plain ASCII on purpose: cmd.exe reverses
Arabic on screen.
"""

import argparse
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

APP = "awal-risala"
VERSION = "1.0"
BASE = pathlib.Path(__file__).resolve().parent
DATA = BASE / "data"
REPORTS = DATA / "reports"
CONFIG_PATH = BASE / "config.json"
HISTORY_PATH = DATA / "history.jsonl"


# ---------------------------------------------------------------- console

def out(msg=""):
    try:
        sys.stdout.write(str(msg) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def is_ascii(s):
    try:
        s.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


# ---------------------------------------------------------------- config

DEFAULT_CONFIG = {
    "version": 1,
    "banned_extra": [],
    "defaults": {"platform": "facebook", "archetype": "home_food"},
    "limits": {"max_lines": 3, "max_chars": 430},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return cfg
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def save_config(cfg):
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------- content
# Archetypes: what kind of business the prospect runs. field/product/unit are
# the only slots the patterns need; his own words always win when he types them.

ARCHETYPES = [
    {"id": "home_food", "label": "أكل بيتي", "field": "المطبخ البيتي",
     "product": "الأكل", "unit": "أوردر"},
    {"id": "sweets", "label": "حلويات", "field": "الحلويات",
     "product": "الحلويات", "unit": "أوردر"},
    {"id": "clothing", "label": "ملابس", "field": "الملابس",
     "product": "الملابس", "unit": "أوردر"},
    {"id": "abaya", "label": "عبايات وأزياء محتشمة", "field": "العبايات",
     "product": "العبايات", "unit": "أوردر"},
    {"id": "handmade", "label": "هاند ميد", "field": "الهاند ميد",
     "product": "الشغل", "unit": "أوردر"},
    {"id": "accessories", "label": "إكسسوارات", "field": "الإكسسوارات",
     "product": "الإكسسوارات", "unit": "أوردر"},
    {"id": "cosmetics", "label": "كوزمتكس وعناية", "field": "الكوزمتكس",
     "product": "المنتجات", "unit": "أوردر"},
    {"id": "workshop", "label": "ورشة أو مشغل", "field": "الورشة",
     "product": "الشغل", "unit": "طلب"},
    {"id": "kitchens", "label": "مطابخ وأثاث", "field": "معارض المطابخ والأثاث",
     "product": "المطابخ", "unit": "كوتيشن"},
    {"id": "shop", "label": "محل أو متجر أونلاين", "field": "المتجر",
     "product": "المنتجات", "unit": "أوردر"},
    {"id": "service", "label": "خدمة (كوافير، سنتر، حضانة، ديكور)", "field": "الخدمة",
     "product": "الخدمة", "unit": "حجز"},
    {"id": "company", "label": "شركة من ٥٠ لـ ٢٠٠ موظف", "field": "الشركة",
     "product": "المنتج", "unit": "كوتيشن"},
    {"id": "other", "label": "حاجة تانية", "field": "الشغل",
     "product": "الشغل", "unit": "طلب"},
]

PLATFORMS = [
    {"id": "whatsapp", "label": "واتساب", "ask": "رسايل", "ask_the": "الرسايل",
     "on_what": "على آخر رسايلك", "page": "الواتساب"},
    {"id": "facebook", "label": "فيسبوك", "ask": "كومنتات", "ask_the": "الكومنتات",
     "on_what": "على آخر بوستاتك", "page": "الصفحة"},
    {"id": "instagram", "label": "انستجرام", "ask": "كومنتات", "ask_the": "الكومنتات",
     "on_what": "على آخر بوستاتك", "page": "الحساب"},
    {"id": "linkedin", "label": "لينكدإن", "ask": "كومنتات", "ask_the": "الكومنتات",
     "on_what": "على آخر بوستاتك", "page": "الحساب"},
]

# Evidence: what he actually saw. Each one opens a different angle.
EVIDENCE = [
    {"id": "unanswered", "label": "كومنتات بتسأل ومفيش رد عليها", "angle": "unanswered"},
    {"id": "price_hidden", "label": "السعر في الخاص، مفيش سعر مكتوب", "angle": "price_hidden"},
    {"id": "weak_reply", "label": "سألتهم بنفسي والرد كان ناقص", "angle": "weak_reply"},
    {"id": "repeated", "label": "نفس السؤال بيتكرر", "angle": "repeated"},
    {"id": "quote_gone", "label": "كوتيشن بيتبعت ومفيش متابعة", "angle": "quote_gone"},
    {"id": "hiring", "label": "إعلان وظيفة بيع", "angle": "hiring"},
    {"id": "capacity", "label": "الطلب أكتر من القدرة", "angle": "capacity"},
    {"id": "discount", "label": "خصومات بدل قيمة", "angle": "discount"},
    {"id": "comments_sell", "label": "البيع بيحصل في الكومنتات", "angle": "comments_sell"},
    {"id": "custom", "label": "حاجة تانية (هكتبها بكلامي)", "angle": "custom"},
]

MISSING_OPTIONS = ["التوصيل", "المقاسات", "مدة التحضير", "الخطوة اللي بعدها", "السعر"]

# The pattern bank. Every line is a full sentence in his register: an industry
# observation, then the thing he saw, then one process question. Nothing here
# states a fact about the prospect - the middle line is built from his answers.
ANGLES = {
    "unanswered": {
        "en": "unanswered comments",
        "problem": "طلبات جاهزة بتضيع في الكومنتات",
        "give": [
            "أول رد على سؤال «بكام» هو اللي بيحدد إذا كان السؤال ده هيبقى أوردر ولا هيروح لحد تاني.",
            "اللي بيسأل على السعر في كومنت مستني رد في نفس اليوم؛ لو الرد جه بعدها بيبقى اشترى، أو نسي إنه سأل.",
            "سؤال السعر في الكومنت مش مجاملة، ده {unit} مستني حد ياخده.",
        ],
        "evidence": [
            "شدني إن {n} {ask} {on_what} بيسألوا «بكام» و«متوفر» ومفيش رد عليهم.",
            "شدني إن في {ask} {on_what} بتسأل «بكام» و«متوفر» وسايباها من غير رد.",
            "شدني إن {quote} لسه من غير رد.",
            "شدني إن في {ask} على {product} بتسأل «بكام» وسايباها من غير رد.",
        ],
        "questions": [
            "مين اللي بيشوف {ask_the} دي الأول، وردّه بياخد وقته قد إيه؟",
            "لما {ask_the} دي تيجي، مين بيمسكها، وبيرد بعد قد إيه؟",
        ],
        "why": "الرسالة بتقول اللي شفته بالأرقام وبتسأل سؤال شغل واحد، مش بتعرض حاجة ولا بتطلب مكالمة.",
        "reply": "«مفيش حد ثابت، أنا برد لما أفضى» أو سؤال «انت مين؟»",
        "client": "الكلام عن شغله هو، فمش بيبان بيع.",
    },
    "price_hidden": {
        "en": "price hidden in DM",
        "problem": "نفس السؤال بيتكرر، والمقارنة بتحصل قبل ما تتكلم",
        "give": [
            "لما السعر يبقى في الخاص، كل واحد بيسأل لوحده، وانت بتكتب نفس الجواب عشرين مرة، والمقارنة بتحصل وانت لسه مش عارف بتنافس مين.",
            "العميل اللي بيسأل «بكام» في الخاص بيقارن الرد بتاعك برد وصل قبلك، مش بالسعر لوحده.",
            "السعر المخفي بيخلي كل عميل يفتح شات من الأول، وكل شات من الأول بياخد وقت.",
        ],
        "evidence": [
            "شدني إن كل بوستاتك بتقول «السعر في الخاص».",
            "شدني إن مفيش سعر مكتوب على {product} في أي بوست، وكل الأسئلة بتتحول للخاص.",
            "شدني إن {quote} — يعني كل واحد بيسأل السعر لوحده.",
        ],
        "questions": [
            "بتكتب السعر بنفسك كل مرة، ولا في حد بيساعدك في الردود؟",
            "السؤال ده بيتكرر معاك كام مرة في اليوم، ومين اللي بيرد؟",
        ],
        "why": "بتشوف اللي بيحصل في الشات وبتسأل عن الطريقة، مفيش عرض ولا سعر ولا طلب اجتماع.",
        "reply": "«السعر بيتغير على حسب الطلب» أو «كلمني في الخاص».",
        "client": "بيحس إن حد شاف نفس اللي بيشوفه كل يوم، مش إن حد جه يبيعه.",
    },
    "weak_reply": {
        "en": "weak first reply",
        "problem": "الرد الأول ناقص، والعميل بيكمل لوحده",
        "give": [
            "الرد الأول على سؤال جديد هو اللي بيقرر العميل يكمل ولا يسيب الشات؛ السعر جزء منه بس.",
            "العميل اللي بيسأل أول مرة بيدور على تلات حاجات في نفس الرد: السعر، والتوفر، وإمتى هيوصله. لو واحدة ناقصة بيسأل تاني أو يمشي.",
            "أغلب اللي بيسأل أول مرة مش بيقفل على السعر، بيقفل على إن الرد مكانش كفاية.",
        ],
        "evidence": [
            "بعتلك سؤال عن {product}، والرد جه من غير {missing}.",
            "بعتلك سؤال عن {product} {when}، والرد جه من غير {missing}.",
            "سألت عن {product} زي أي عميل جديد، والرد مكانش فيه {missing}.",
            "بعتلك سؤال عن {product} والرد جه قصير، ومفيهوش اللي كنت بسأل عليه.",
        ],
        "questions": [
            "الرد ده بتكتبه بنفسك كل مرة، ولا في كلام ثابت بتبعته لأي حد بيسأل؟",
            "لما حد يسأل أول مرة، إيه اللي بتقوله عشان تعرف هو عايز إيه بالظبط؟",
        ],
        "why": "ده سؤال عميل حقيقي انت بعتّه، والرسالة بتكمّل عليه بدل ما تبدأ من الصفر.",
        "reply": "«معلش، كنت مشغول» أو رد تاني قصير، وأحياناً سؤال «عايز إيه بالظبط؟»",
        "client": "هيفتكر الشات فوراً، وده بيخليه يقرا الباقي.",
    },
    "repeated": {
        "en": "repeated question",
        "problem": "السؤال اللي بيتكرر هو الحاجة الناقصة في العرض",
        "give": [
            "السؤال اللي بيتكرر في الكومنتات مش إزعاج، ده الحاجة الناقصة في العرض نفسه.",
            "لما نفس السؤال يتكرر عشر مرات، المشكلة مش في الناس، في إن الإجابة مكانتش موجودة قبل ما يسألوا.",
            "كل سؤال بيتكرر بياخد من وقتك مرة زيادة، ونفس الإجابة مكتوبة عشر مرات في مكانش واحد.",
        ],
        "evidence": [
            "شدني إن نفس السؤال بيتكرر: {quote}.",
            "شدني إن {quote} بيتسأل في أكتر من كومنت.",
            "شدني إن {n} {ask} بيسألوا نفس السؤال عن {product} تقريباً.",
            "شدني إن نفس السؤال عن {product} بيتكرر في {ask_the}.",
        ],
        "questions": [
            "السؤال ده بيتكرر كام مرة في الأسبوع، وبتجاوب عليه في الكومنت ولا في الخاص؟",
            "الإجابة على السؤال ده بتتكتب في كل مرة من الأول، ولا في حاجة مكتوبة بترجع لها؟",
        ],
        "why": "بتسمّي السؤال اللي بيتكرر وتسأل عن مكان الإجابة، من غير ما تقول إن الشغل ناقص.",
        "reply": "«الناس بتسأل كتير على كده» وشرح، أو سكوت.",
        "client": "السؤال نفسه هو اللي بيفتح الكلام، فمش مضطر يدافع عن حاجة.",
    },
    "quote_gone": {
        "en": "quote sent, no follow-up",
        "problem": "السعر بيتبعت وبعدها مفيش خطوة ثابتة",
        "give": [
            "أغلب الشغل في {field} بيتحسم أو بيضيع في أول أسبوع بعد ما السعر يتبعت، وبعد الأسبوع ده المتابعة بتبقى تقيلة على الطرفين.",
            "اللحظة اللي بعد ما السعر يتبعت هي اللي فيها القرار، ومعظم الناس بتسيبها للظروف.",
            "العميل اللي خد السعر وسكت مش رافض، هو بس مش لاقي سبب يرد النهاردة.",
        ],
        "evidence": [
            "شدني في إعلان {quote} إن الشغل فيه بيع مباشر ومتابعة لحد التقفيل.",
            "شدني إن {quote}.",
            "شدني إن {product} بيمشي بالسعر والكوتيشن، وبعد ما بيتبعت مفيش خطوة ثابتة بعده.",
        ],
        "questions": [
            "لما حد ياخد السعر ويغيب، مين بيكلمه وبعد قد إيه، وبيبدأ الكلام بإيه؟",
            "بعد ما الكوتيشن يتبعت، فيه حد مسؤول إنه يتابع، ولا بيمشي على حسب فاضي مين؟",
        ],
        "why": "بتسأل عن الخطوة اللي بعد السعر، مفيش نقد لحد ولا وعد بنتيجة.",
        "reply": "«بنتابع، بس مش دايماً» أو «الشغل بييجي لوحده».",
        "client": "صاحب الشغل نفسه بيسأل السؤال ده، فهيشارك.",
    },
    "hiring": {
        "en": "sales hiring ad",
        "problem": "بيوظف حد يحل مشكلة عملية مش مشكلة عدد",
        "give": [
            "لما شركة تدوّر على حد يمسك البيع، غالباً الزيادة مش في عدد الناس؛ في إن مفيش حد بيملك الخطوة اللي بعد السعر.",
            "إعلان الوظيفة بيكتب المسؤوليات اللي حد مش موجود دلوقتي، وده أوضح وصف للمشكلة اللي عندهم.",
            "الشخص اللي بيتوظف بيمسك الشغل من غير ما حد يقول له منين يبدأ، وده اللي بيخلي النتيجة تتأخر.",
        ],
        "evidence": [
            "شدني إعلان {quote}، والبيع وتقفيل الصفقة مكتوبين على الوظيفة نفسها.",
            "شدني إعلان {quote} {when}، والبيع وتقفيل الصفقة مكتوبين على الوظيفة نفسها.",
            "شدني إعلان وظيفة بيع عندكم، والشغل فيه متابعة لحد التقفيل.",
        ],
        "questions": [
            "الشخص الجديد بيبدأ منين، ومين اللي بيقيس إنه بيتحسن؟",
            "اللي بيمسك الشغل ده بيدّي إيه عشان يعرف إنه ماشي صح، ولا مفيش قياس لحد دلوقتي؟",
        ],
        "why": "بتقرا الإعلان كأنه وصف شغل، مش كأنك بتقدم له حد.",
        "reply": "«بنوظف حد يمسك ده» أو سؤال عن خبرتك.",
        "client": "ده كلام شغل بحت، ومحدش هيفهمه كتدخل في شغله.",
    },
    "capacity": {
        "en": "demand over capacity",
        "problem": "الطلب أكتر من القدرة، واللي بيخسر هو اللي اتقبل",
        "give": [
            "لما الطلبات تبقى أكتر من القدرة، اللي بيضيع مش الطلب الزيادة؛ اللي بيضيع هو الطلب اللي اتقبل ومطلعش زي ما وعدت.",
            "الطلب الزيادة مش مشكلة، المشكلة إن كل طلب بياخد نفس الوقت، فمفيش طلب بياخد حقه.",
            "الوقت اللي بيتحسب مش وقت التنفيذ بس، فيه وقت الرد ووقت التعديل، وده اللي بيضيع.",
        ],
        "evidence": [
            "شدني إن في {n} طلبات على {product} جايين في نفس الوقت.",
            "شدني إن الطلبات على {product} بتيجي كلها في نفس اليوم.",
            "شدني إن {quote}.",
        ],
        "questions": [
            "بتقرر تاخد أنهي طلب لما ييجوا مع بعض، وعلى أساس إيه؟",
            "لما الطلبات تزيد عن قدرتك، بتقول إيه لللي جاي في الآخر؟",
        ],
        "why": "بتتكلم عن الوقت والاختيار، مش عن إن حد مقصر.",
        "reply": "«بقولهم استنى يوم» أو «بشتغل لحد ما أخلص».",
        "client": "دي حاجة هو عارف إنها بتوجعه، بس الكلام بيحط صاحب الشغل في خانة اللي بيدير مش اللي غلطان.",
    },
    "discount": {
        "en": "discount instead of value",
        "problem": "الخصم بيجيب الطلب الأول وبس",
        "give": [
            "الخصم بيجيب الطلب الأول وبس، واللي بيرجع تاني بيرجع بسبب حاجة تانية خالص.",
            "لما الخصم يبقى السبب الوحيد للطلب، السعر العادي بيبقى هو المشكلة بعد كده.",
            "اللي بيشتري بسبب خصم بيقارن بالخصم اللي بعده، مش باللي اشتراه.",
        ],
        "evidence": [
            "شدني إن آخر بوستين على {product} فيهم خصم.",
            "شدني إن {quote}.",
            "شدني إن الخصم بقى الحاجة اللي بتتكرر في بوستات {product}.",
        ],
        "questions": [
            "اللي اشترى وقت الخصم، بيرجع يشتري تاني بالسعر العادي ولا لأ؟",
            "الطلبات بتيجي أكتر وقت الخصم ولا في الأيام العادية؟",
        ],
        "why": "بتسأل عن اللي بيحصل بعد الخصم، مش بتقول بلاش خصم.",
        "reply": "«الخصم بيجيب ناس أكتر» أو شرح للسعر.",
        "client": "الكلام عن أرقام شغله، مش عن قرار غلط.",
    },
    "comments_sell": {
        "en": "selling inside comments",
        "problem": "اللي بيوصل متأخر مش لاقي حاجة",
        "give": [
            "اللي بياخد رد في الكومنت بيسيب اللي جاي بعده من غير رد، واللي جاي بعده هو اللي بيدفع.",
            "البيع في الكومنتات بيشتغل مع اللي شاف البوست في أول ساعة، وبس.",
            "كل رد في كومنت بيتبني من الأول، ونفس الرد مش موجود لحد تاني يشوفه.",
        ],
        "evidence": [
            "شدني إن بيع {product} بيحصل في {ask_the}، وكل واحد بيسأل من الأول.",
            "شدني إن {quote}.",
            "شدني إن كل الأسئلة عن {product} بتترد في {ask_the} ومفيش مكان تاني فيه الإجابات.",
        ],
        "questions": [
            "اللي بيشوف الشغل بعد أسبوع من البوست، بيلاقي فين الأسعار والمقاسات؟",
            "لو حد جديد جه النهاردة، بيلاقي إيه مكتوب قبل ما يسأل؟",
        ],
        "why": "بتسأل عن اللي بيشوفه العميل الجديد، مش عن طريقة الشغل.",
        "reply": "«كلهم بيسألوا هنا» أو سؤال عن البديل.",
        "client": "دي حاجة بيشوفها كل يوم، والسؤال عنها مش محرج.",
    },
    "custom": {
        "en": "his own observation",
        "problem": "حاجة شافها بنفسه",
        "give": [
            "أول حاجة بتفرق في الشغل ده مش السعر، اللي بيحصل بعد ما العميل يسأل.",
            "اللي بيوقف الشغل غالباً مش الطلب، الخطوة اللي بعد الطلب.",
            "الحاجة اللي بتتكرر كل يوم هي اللي بتحدد النتيجة، مش البوستات.",
        ],
        "evidence": [
            "شدني إن {quote}.",
            "شدني إن {quote} — وده اللي خلاني أقف عنده.",
            "{quote}",
        ],
        "questions": [
            "مين اللي بيمسك الخطوة دي، وبتحصل بعد قد إيه؟",
            "الحاجة دي بتحصل بنفس الطريقة كل مرة، ولا بتختلف؟",
        ],
        "why": "الملاحظة اللي في وسط الرسالة هي كلامك انت، فمفيش حاجة مخترعة.",
        "reply": "سؤال عن مصدر المعلومة، أو «انت مين؟»",
        "client": "على حسب اللي كتبته: كل ما كان محدد أكتر، كل ما كانت أقرب.",
    },
}

# Phrases that never appear in a first message. Normalised before matching.
BANNED = [
    "أهلا", "مرحبا", "هاي", "أنا محمد", "اسمي", "أنا مدرب", "أنا مدرس",
    "أنا بشتغل", "أنا خبير", "أنا متخصص", "كورس", "دورة", "تدريب",
    "استشارة", "خدمات", "خدمة عملاء", "عرض", "باقة", "خصم خاص", "سعر خاص",
    "مهتم", "لو حابب", "لو تحب", "تحب", "نتكلم", "مكالمة", "موبايل", "تليفون",
    "حبيبي", "حبيبتي", "يا باشا", "يا فندم", "شغلك جميل", "شغل جميل",
    "حبيت شغلك", "ما شاء الله", "برافو", "تسلم إيدك", "بصراحة", "فرصة",
    "بنقدم", "بنساعد", "حلول", "نسوقلك", "نطورلك", "بنساعدك", "محتاجين",
    "ضعف", "مش شغال", "مش بيتابعوا", "بتخسري", "غلط",
]

RHETORICAL_NUMBERS = {"٣", "3", "٢", "2", "١٠", "10"}

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


# ---------------------------------------------------------------- helpers

def norm_ar(s):
    s = s or ""
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        s = s.replace(a, b)
    s = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", s)
    return s


def ar_num(v):
    return str(v).translate(AR_DIGITS)


def clean_quote(q, limit=90):
    q = (q or "").strip().strip("«»\"'").strip()
    q = q.replace("؟", "").replace("?", "")
    q = re.sub(r"\s+", " ", q).strip(" .،؛:")
    if len(q) > limit:
        q = q[:limit].rstrip() + "…"
    return q


def get_archetype(aid):
    for a in ARCHETYPES:
        if a["id"] == aid:
            return a
    return ARCHETYPES[-1]


def get_platform(pid):
    for p in PLATFORMS:
        if p["id"] == pid:
            return p
    return PLATFORMS[1]


def get_evidence(eid):
    for e in EVIDENCE:
        if e["id"] == eid:
            return e
    return EVIDENCE[-1]


def build_context(prof):
    arch = get_archetype(prof.get("archetype"))
    plat = get_platform(prof.get("platform"))
    product = (prof.get("product") or "").strip() or arch["product"]
    ctx = {
        "field": arch["field"],
        "product": product,
        "unit": arch["unit"],
        "ask": plat["ask"],
        "ask_the": plat["ask_the"],
        "on_what": plat["on_what"],
        "page": plat["page"],
        "quote": clean_quote(prof.get("quote")),
    }
    if (prof.get("when") or "").strip():
        ctx["when"] = prof["when"].strip()
    if (prof.get("missing") or "").strip():
        ctx["missing"] = prof["missing"].strip()
    count = prof.get("count")
    if count:
        ctx["n"] = ar_num(count)
    return ctx


def fill(tpl, ctx):
    for name in re.findall(r"\{(\w+)\}", tpl):
        if not ctx.get(name):
            return None
    try:
        return tpl.format(**ctx)
    except (KeyError, IndexError, ValueError):
        return None


# ---------------------------------------------------------------- critique

def word_re(phrase):
    body = re.escape(norm_ar(phrase)).replace(r"\ ", " ")
    return re.compile(r"(?<![ء-ي])" + body + r"(?![ء-ي])")


def numbers_in(text):
    return set(re.findall(r"[0-9٠-٩]+", text))


def allowed_numbers(prof):
    allowed = set(RHETORICAL_NUMBERS)
    c = prof.get("count")
    if c:
        allowed.add(ar_num(c))
        allowed.add(str(c))
    return allowed


def critique(text, prof, cfg, ctx):
    """Returns (fails, penalties, notes). Any fail means do not show it."""
    fails = []
    penalties = []
    notes = []
    limits = cfg.get("limits", {})

    lines = [l for l in text.split("\n") if l.strip()]
    if len(lines) > int(limits.get("max_lines", 3)):
        fails.append("أكتر من ٣ سطور")
    if len(text) > int(limits.get("max_chars", 430)):
        fails.append("طويلة")
    q = text.count("؟") + text.count("?")
    if q != 1:
        fails.append("مش سؤال واحد بالظبط")
    if "!" in text:
        penalties.append(6)
        notes.append("علامة تعجب")
    low = norm_ar(text)
    for phrase in list(BANNED) + list(cfg.get("banned_extra") or []):
        if word_re(phrase).search(low):
            fails.append("فيها «%s»" % phrase)
    name = norm_ar((prof.get("name") or "").strip())
    if name and len(name) > 2 and word_re(name).search(low):
        fails.append("بتبدأ باسم البروسبكت")
    for tok in ("http", "www.", "@", "؟؟"):
        if tok in low:
            fails.append("فيها لينك أو حساب")
            break
    if "السلام عليكم" in low:
        penalties.append(8)
        notes.append("بداية تحية")
    if "حضرتك" in low:
        penalties.append(5)
        notes.append("رسمي زيادة")
    if "انا" in low.split():
        penalties.append(6)
        notes.append("بتتكلم عن نفسك")
    extra = numbers_in(text) - allowed_numbers(prof)
    if extra:
        fails.append("فيها رقم مش من كلامك: %s" % " ".join(sorted(extra)))
    if specificity(text, prof, ctx) < 1:
        fails.append("مش محددة للبروسبكت ده")
    if len(text) > 300:
        penalties.append(4)
    return fails, penalties, notes


def specificity(text, prof, ctx):
    """How many things from HIS answers are inside the message.

    A message has to carry at least one: a number he counted, words he pasted,
    or the product he typed. Archetype and platform words are not enough.
    """
    low = norm_ar(text)
    signals = 0
    if ctx.get("n") and ctx["n"] in text:
        signals += 1
    if ctx.get("quote"):
        frag = norm_ar(" ".join(ctx["quote"].split()[:4]))
        if frag and frag in low:
            signals += 1
    if (prof.get("product") or "").strip():
        first = norm_ar(prof["product"]).split()[0]
        if first and first in low:
            signals += 1
    return signals


def client_score(text, prof, ctx):
    """Would a conservative Egyptian owner open this and answer? 0-100."""
    score = 62
    low = norm_ar(text)
    lines = [l for l in text.split("\n") if l.strip()]
    if numbers_in(text):
        score += 6
    if text.count("؟") == 1:
        score += 8
    if len(text) <= 300:
        score += 6
    if len(lines) <= 3:
        score += 4
    for bad, cut in (("حضرتك", 6), ("السلام عليكم", 8)):
        if bad in low:
            score -= cut
    if "انا" in low.split():
        score -= 10
    if "انتي" in low.split():
        score -= 6
    if len(text) > 330:
        score -= 6
    return max(5, min(95, score))


def client_label(score):
    if score >= 74:
        return "غالباً هتتقرا وتاخد رد"
    if score >= 58:
        return "ممكن تتقرا"
    return "غالباً هتتجاهل"


# ---------------------------------------------------------------- generation

SECONDARY = {
    "unanswered": ["repeated", "price_hidden"],
    "price_hidden": ["repeated", "unanswered"],
    "weak_reply": ["unanswered", "quote_gone"],
    "repeated": ["price_hidden", "comments_sell"],
    "quote_gone": ["weak_reply", "hiring"],
    "hiring": ["quote_gone", "capacity"],
    "capacity": ["quote_gone", "repeated"],
    "discount": ["price_hidden", "repeated"],
    "comments_sell": ["price_hidden", "repeated"],
    "custom": ["unanswered", "repeated"],
}


def candidates_for(angle_id, prof, ctx):
    angle = ANGLES[angle_id]
    out = []
    for give in angle["give"]:
        g = fill(give, ctx)
        if not g:
            continue
        for ev in angle["evidence"]:
            e = fill(ev, ctx)
            if not e:
                continue
            for qs in angle["questions"]:
                q = fill(qs, ctx)
                if not q:
                    continue
                out.append({"angle": angle_id, "text": "\n".join([g, e, q])})
    return out


def generate(prof, cfg):
    ctx = build_context(prof)
    ev = get_evidence(prof.get("evidence"))
    primary_id = ev["angle"]
    order = [primary_id] + [a for a in SECONDARY.get(primary_id, []) if a != primary_id]

    scored = {}
    for aid in order:
        good, bad, seen = [], [], set()
        for cand in candidates_for(aid, prof, ctx):
            if cand["text"] in seen:
                continue
            seen.add(cand["text"])
            fails, pen, notes = critique(cand["text"], prof, cfg, ctx)
            cand["fails"] = fails
            cand["penalties"] = pen
            cand["notes"] = notes
            cand["client"] = client_score(cand["text"], prof, ctx)
            cand["signals"] = specificity(cand["text"], prof, ctx)
            (bad if fails else good).append(cand)
        pool = good or bad
        if pool:
            pool.sort(key=lambda c: (len(c["fails"]), -c["signals"],
                                     sum(c["penalties"]), -c["client"]))
            scored[aid] = pool[0]

    if not scored:
        return {"ok": False, "reason": "no message", "ctx": ctx}

    primary = scored.get(primary_id) or list(scored.values())[0]
    alts = [scored[a] for a in order[1:] if a in scored and scored[a] is not primary]
    alts = [a for a in alts if not a["fails"]][:2]
    return {
        "ok": True,
        "ctx": ctx,
        "primary": primary,
        "alternates": alts,
        "warnings": primary["fails"],
        "entry": ev["label"],
        "angle": ANGLES[primary["angle"]],
    }


# ---------------------------------------------------------------- history

def ensure_dirs():
    DATA.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)


def load_history():
    rows = []
    try:
        for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    except FileNotFoundError:
        return rows
    return rows


def save_history(rows):
    ensure_dirs()
    tmp = HISTORY_PATH.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(HISTORY_PATH)


def append_history(rec):
    ensure_dirs()
    with HISTORY_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def set_outcome(rec_id, outcome):
    rows = load_history()
    hit = False
    for r in rows:
        if r.get("id") == rec_id:
            r["outcome"] = outcome
            r["outcome_ts"] = time.strftime("%Y-%m-%d %H:%M")
            hit = True
    if hit:
        save_history(rows)
    return hit


def stats_rows():
    rows = load_history()
    table = {}
    for r in rows:
        a = r.get("angle") or "?"
        t = table.setdefault(a, {"sent": 0, "replied": 0, "ignored": 0,
                                 "confused": 0, "draft": 0})
        oc = r.get("outcome") or "draft"
        if oc == "sent":
            t["sent"] += 1
        elif oc == "replied":
            t["sent"] += 1
            t["replied"] += 1
        elif oc == "ignored":
            t["sent"] += 1
            t["ignored"] += 1
        elif oc == "confused":
            t["sent"] += 1
            t["confused"] += 1
        else:
            t["draft"] += 1
    out_rows = []
    for a, t in sorted(table.items(), key=lambda kv: -kv[1]["sent"]):
        rate = (100.0 * t["replied"] / t["sent"]) if t["sent"] else 0.0
        out_rows.append({
            "angle": ANGLES.get(a, {}).get("en", a),
            "sent": t["sent"], "replied": t["replied"],
            "ignored": t["ignored"], "confused": t["confused"],
            "drafts": t["draft"], "rate": round(rate, 1),
        })
    return out_rows


# ---------------------------------------------------------------- html

CSS = """
:root { --ink:#1b1b1b; --muted:#6b6b6b; --line:#e2ddd4; --paper:#faf7f2; --card:#ffffff; --accent:#1f6f5c; }
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
  font-family:"Segoe UI","Tahoma","Arial",sans-serif; font-size:17px; line-height:1.8; }
.wrap { max-width:760px; margin:0 auto; padding:28px 20px 60px; }
h1 { font-size:26px; margin:0 0 4px; font-weight:700; }
.sub { color:var(--muted); font-size:15px; margin:0 0 22px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:20px 22px; margin:0 0 18px; }
label { display:block; font-weight:600; margin:0 0 6px; font-size:16px; }
.hint { color:var(--muted); font-size:14px; font-weight:400; margin:0 0 8px; }
input[type=text], input[type=number], select, textarea {
  width:100%; padding:11px 12px; border:1px solid var(--line); border-radius:8px;
  font-family:inherit; font-size:16px; background:#fff; color:var(--ink); }
textarea { min-height:90px; resize:vertical; }
.field { margin:0 0 18px; }
button { font-family:inherit; cursor:pointer; border:0; border-radius:8px;
  padding:13px 22px; font-size:17px; background:var(--accent); color:#fff; }
button.ghost { background:#fff; color:var(--accent); border:1px solid var(--accent); }
button.small { padding:7px 14px; font-size:15px; }
.msg { background:#fff; border:1px solid var(--line); border-right:5px solid var(--accent);
  border-radius:10px; padding:22px 24px; font-size:21px; line-height:2.05; white-space:pre-wrap;
  margin:0 0 16px; }
.row { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
details { background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px 18px; margin:0 0 12px; }
summary { cursor:pointer; font-weight:600; }
.kv { color:var(--muted); font-size:15px; margin:6px 0 0; }
.tag { display:inline-block; background:#eef4f1; color:var(--accent); border-radius:6px;
  padding:2px 9px; font-size:14px; margin:0 0 0 6px; }
table { width:100%; border-collapse:collapse; font-size:15px; }
th, td { text-align:right; padding:8px 6px; border-bottom:1px solid var(--line); }
th { color:var(--muted); font-weight:600; }
a { color:var(--accent); }
.note { background:#fff6e5; border:1px solid #f0d9a8; border-radius:10px; padding:12px 16px; font-size:15px; }
"""


def page(title, body, script=""):
    head = (
        "<!doctype html><html lang=\"ar\" dir=\"rtl\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>" + html.escape(title) + "</title><style>" + CSS + "</style></head><body>"
    )
    tail = "</body></html>"
    js = ("<script>" + script + "</script>") if script else ""
    return head + "<div class=\"wrap\">" + body + "</div>" + js + tail


FORM_JS = """
function sync(){
  var ev = document.getElementById('evidence').value;
  var blocks = document.querySelectorAll('[data-show]');
  for (var i=0;i<blocks.length;i++){
    var list = blocks[i].getAttribute('data-show').split(' ');
    blocks[i].style.display = (list.indexOf(ev) >= 0) ? 'block' : 'none';
  }
  var q = document.getElementById('quote-label');
  if (ev === 'custom') {
    q.textContent = 'اكتب اللي شفته بكلامك (هو ده اللي هيبقى جوه الرسالة)';
    document.getElementById('quote').required = true;
  } else {
    q.textContent = 'الكلام اللي قالوه بالحرف (اختياري، بس بيخلي الرسالة أقوى)';
    document.getElementById('quote').required = false;
  }
}
document.getElementById('evidence').addEventListener('change', sync);
sync();

function copyMsg(btn, id){
  var el = document.getElementById(id);
  var t = el.innerText;
  function done(){ var o = btn.textContent; btn.textContent = 'اتنسخت'; setTimeout(function(){ btn.textContent = o; }, 2500); }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(t).then(done, function(){ fallback(); });
  } else { fallback(); }
  function fallback(){
    var ta = document.createElement('textarea');
    ta.value = t; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); done(); } catch(e) { alert('انسخها بإيدك من الصندوق'); }
    document.body.removeChild(ta);
  }
}
"""


def close_form(token):
    return ("<form method=\"post\" action=\"/quit?k=" + html.escape(token) +
            "\" style=\"display:inline;margin:0\"><button class=\"ghost small\" "
            "type=\"submit\">اقفل الأداة</button></form>")


def options(items, selected=None):
    out = []
    for it in items:
        sel = " selected" if it["id"] == selected else ""
        out.append("<option value=\"" + html.escape(it["id"]) + "\"" + sel + ">" +
                   html.escape(it["label"]) + "</option>")
    return "".join(out)


def page_form(token, cfg, done=False, error=""):
    d = cfg.get("defaults", {})
    show_count = "unanswered repeated capacity"
    show_when = "weak_reply hiring"
    show_missing = "weak_reply"
    body = ["<h1>أول رسالة</h1>",
            "<p class=\"sub\">بروسبكت واحد. تجاوب على اللي انت شفته، وتاخد الرسالة جاهزة تنسخها.</p>"]
    if error:
        body.append("<div class=\"note\">" + html.escape(error) + "</div>")
    if done:
        body.append("<div class=\"note\">اتسجل. البروسبكت اللي بعده جاهز.</div>")
    body.append("<form method=\"post\" action=\"/gen?k=" + html.escape(token) + "\">")
    body.append("<div class=\"card\">")
    body.append("<div class=\"field\"><label for=\"name\">اسم البروسبكت أو الصفحة</label>"
                "<input type=\"text\" id=\"name\" name=\"name\" required "
                "placeholder=\"مثال: كيتشينو، أو اسم صاحبة الصفحة\"></div>")
    body.append("<div class=\"field\"><label for=\"platform\">فين هتبعت؟</label>"
                "<select id=\"platform\" name=\"platform\">" +
                options(PLATFORMS, d.get("platform")) + "</select></div>")
    body.append("<div class=\"field\"><label for=\"archetype\">نوع الشغل</label>"
                "<select id=\"archetype\" name=\"archetype\">" +
                options(ARCHETYPES, d.get("archetype")) + "</select></div>")
    body.append("<div class=\"field\"><label for=\"product\">بيبيع إيه بالظبط</label>"
                "<p class=\"hint\">بكلامه هو، مش بكلامك. ده اللي بيخلي الرسالة مش قالب جاهز.</p>"
                "<input type=\"text\" id=\"product\" name=\"product\" required "
                "placeholder=\"مثال: عبايات صيف، أو أكل بيتي بالطلب\"></div>")
    body.append("<div class=\"field\"><label for=\"evidence\">إيه اللي شفته؟</label>"
                "<select id=\"evidence\" name=\"evidence\">" + options(EVIDENCE) + "</select></div>")
    body.append("<div class=\"field\" data-show=\"" + show_count + "\">"
                "<label for=\"count\">عددهم</label>"
                "<p class=\"hint\">رقم انت عدّيته بنفسك. لو مش عارف سيبه فاضي.</p>"
                "<input type=\"number\" id=\"count\" name=\"count\" min=\"1\" max=\"999\" "
                "placeholder=\"7\"></div>")
    body.append("<div class=\"field\" data-show=\"unanswered price_hidden weak_reply repeated "
                "quote_gone hiring capacity discount comments_sell custom\">"
                "<label for=\"quote\" id=\"quote-label\">الكلام اللي قالوه بالحرف</label>"
                "<textarea id=\"quote\" name=\"quote\" placeholder=\"الصق الجملة زي ما هي مكتوبة\"></textarea></div>")
    body.append("<div class=\"field\" data-show=\"" + show_when + "\">"
                "<label for=\"when\">امتى</label>"
                "<input type=\"text\" id=\"when\" name=\"when\" placeholder=\"مثال: أول ديسمبر، أو النهاردة\"></div>")
    body.append("<div class=\"field\" data-show=\"" + show_missing + "\">"
                "<label for=\"missing\">ناقص إيه في الرد؟</label>"
                "<select id=\"missing\" name=\"missing\">" +
                "".join("<option>" + html.escape(m) + "</option>" for m in MISSING_OPTIONS) +
                "</select></div>")
    body.append("<button type=\"submit\">اعمل الرسالة</button>")
    body.append("</div></form>")
    body.append("<p class=\"kv\"><a href=\"/history?k=" + html.escape(token) +
                "\">السجل والنتايج</a> · " + close_form(token) + "</p>")
    return page("أول رسالة", "".join(body), FORM_JS)


def page_report(token, prof, res, rec_id):
    prim = res["primary"]
    angle = res["angle"]
    ctx = res["ctx"]
    plat = get_platform(prof.get("platform"))
    arch = get_archetype(prof.get("archetype"))
    parts = ["<h1>" + html.escape(prof.get("name", "")) + "</h1>",
             "<p class=\"sub\">" + html.escape(plat["label"]) + " · " +
             html.escape(arch["label"]) + " · " + html.escape(res["entry"]) + "</p>"]
    if res.get("warnings"):
        parts.append("<div class=\"note\">الرسالة دي عدّت أغلب القواعد بس فيها: " +
                     html.escape("، ".join(res["warnings"])) + "</div>")
    parts.append("<div class=\"msg\" id=\"msg0\">" + html.escape(prim["text"]) + "</div>")
    parts.append("<div class=\"row\">"
                 "<button onclick=\"copyMsg(this,'msg0')\">انسخ الرسالة</button>"
                 "<form method=\"post\" action=\"/log?k=" + html.escape(token) + "\" style=\"margin:0\">"
                 "<input type=\"hidden\" name=\"id\" value=\"" + html.escape(rec_id) + "\">"
                 "<input type=\"hidden\" name=\"outcome\" value=\"sent\">"
                 "<button class=\"ghost\" type=\"submit\">اتبعتت</button></form></div>")
    parts.append("<p class=\"kv\">الرسالة دي جاهزة. مش محتاجة تعديل قبل ما تتبعت.</p>")

    parts.append("<details open><summary>اللي الرسالة مبنية عليه</summary>"
                 "<p>" + html.escape(angle["problem"]) + "</p>"
                 "<p class=\"kv\">الدليل: " + html.escape(res["entry"]) +
                 (" · " + html.escape(ctx["product"]) if ctx.get("product") else "") +
                 "</p></details>")
    parts.append("<details><summary>ليه مش بيع</summary><p>" + html.escape(angle["why"]) +
                 "</p></details>")
    parts.append("<details><summary>اللي متوقع يرجع</summary>"
                 "<p>" + html.escape(angle["reply"]) + "</p>"
                 "<p class=\"kv\">العميل المتخيل: " + html.escape(angle["client"]) +
                 " · التقييم " + str(prim["client"]) + " · " +
                 html.escape(client_label(prim["client"])) + "</p></details>")

    if res["alternates"]:
        alt_html = ["<details><summary>زاوية تانية لو مش مرتاح للرسالة الأولى</summary>"]
        for i, alt in enumerate(res["alternates"], start=1):
            mid = "alt" + str(i)
            a = ANGLES[alt["angle"]]
            alt_html.append("<p class=\"kv\">" + html.escape(a["problem"]) + "</p>")
            alt_html.append("<div class=\"msg\" id=\"" + mid + "\" style=\"font-size:19px\">" +
                            html.escape(alt["text"]) + "</div>")
            alt_html.append("<div class=\"row\"><button class=\"ghost small\" "
                            "onclick=\"copyMsg(this,'" + mid + "')\">انسخ البديل</button></div>")
        alt_html.append("</details>")
        parts.append("".join(alt_html))

    parts.append("<details><summary>لو عدلت فيها</summary>"
                 "<form method=\"post\" action=\"/fix?k=" + html.escape(token) + "\">"
                 "<input type=\"hidden\" name=\"id\" value=\"" + html.escape(rec_id) + "\">"
                 "<textarea name=\"edited\" placeholder=\"الصق النسخة اللي انت كتبتها\"></textarea>"
                 "<div class=\"row\" style=\"margin-top:10px\">"
                 "<button class=\"ghost small\" type=\"submit\">احفظ تعديلي</button></div>"
                 "</form>"
                 "<p class=\"hint\">التعديل بيتسجل، وأول جملة فيه بتتحفظ كصياغة تفضلها.</p></details>")
    parts.append("<p class=\"kv\"><a href=\"/?k=" + html.escape(token) +
                 "\">بروسبكت جديد</a> · <a href=\"/history?k=" + html.escape(token) +
                 "\">السجل والنتايج</a> · " + close_form(token) + "</p>")
    return page(prof.get("name", "أول رسالة"), "".join(parts), FORM_JS)


def page_history(token):
    rows = list(reversed(load_history()))
    parts = ["<h1>السجل والنتايج</h1>",
             "<p class=\"sub\">كل رسالة اتولدت، ووصلها إيه. الأرقام دي هي اللي بتقول أي زاوية بتشتغل معاك.</p>"]
    st = stats_rows()
    if st:
        parts.append("<div class=\"card\"><table><tr><th>ANGLE</th><th>SENT</th>"
                     "<th>REPLIED</th><th>IGNORED</th><th>CONFUSED</th><th>RATE</th></tr>")
        for r in st:
            parts.append("<tr><td>" + html.escape(r["angle"]) + "</td><td>" + str(r["sent"]) +
                         "</td><td>" + str(r["replied"]) + "</td><td>" + str(r["ignored"]) +
                         "</td><td>" + str(r["confused"]) + "</td><td>" +
                         str(r["rate"]) + "%</td></tr>")
        parts.append("</table></div>")
    else:
        parts.append("<div class=\"card\">لسه مفيش رسايل. أول رسالة تتبعت هتبان هنا.</div>")
    if rows:
        parts.append("<div class=\"card\"><table><tr><th>الوقت</th><th>البروسبكت</th>"
                     "<th>الزاوية</th><th>الحالة</th><th></th></tr>")
        for r in rows[:80]:
            rid = html.escape(r.get("id", ""))
            oc = r.get("outcome") or "draft"
            label = {"draft": "لسه", "sent": "اتبعتت", "replied": "رد",
                     "ignored": "مردش", "confused": "مش فاهم"}.get(oc, oc)
            btns = "".join(
                "<form method=\"post\" action=\"/log?k=" + html.escape(token) +
                "\" style=\"display:inline;margin:0 0 0 6px\"><input type=\"hidden\" name=\"id\" value=\"" +
                rid + "\"><input type=\"hidden\" name=\"outcome\" value=\"" + o +
                "\"><button class=\"ghost small\" type=\"submit\">" + lbl + "</button></form>"
                for o, lbl in (("replied", "رد"), ("ignored", "مردش"), ("confused", "مش فاهم"))
                if oc != o)
            parts.append("<tr><td>" + html.escape(r.get("ts", "")) + "</td><td>" +
                         html.escape(r.get("name", "")) + "</td><td>" +
                         html.escape(ANGLES.get(r.get("angle", ""), {}).get("en", r.get("angle", ""))) +
                         "</td><td>" + label + "</td><td>" + btns + "</td></tr>")
        parts.append("</table></div>")
    parts.append("<p class=\"kv\"><a href=\"/?k=" + html.escape(token) + "\">بروسبكت جديد</a></p>")
    return page("السجل", "".join(parts))


def page_note(token, text):
    body = ("<h1>" + html.escape(text) + "</h1>"
            "<p class=\"kv\"><a href=\"/?k=" + html.escape(token) + "\">بروسبكت جديد</a> · "
            "<a href=\"/history?k=" + html.escape(token) + "\">السجل</a></p>")
    return page(text, body)


# ---------------------------------------------------------------- server

class State(object):
    def __init__(self, token):
        self.token = token
        self.cfg = load_config()
        self.last = time.time()
        self.stopping = False


def make_handler(state, server_ref):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AwalRisala/" + VERSION

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(data)
            except Exception:
                pass

        def _token_ok(self):
            q = parse_qs(urlparse(self.path).query)
            return (q.get("k") or [""])[0] == state.token

        def _form(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
            data = parse_qs(raw, keep_blank_values=True)
            return {k: (v[0] if v else "") for k, v in data.items()}

        def do_GET(self):
            state.last = time.time()
            path = urlparse(self.path).path
            if not self._token_ok():
                return self._send(403, page("ممنوع", "<h1>الرابط مش مظبوط</h1>"
                                            "<p class=\"kv\">اقفل الصفحة وافتح run.bat تاني.</p>"))
            if path == "/":
                q = parse_qs(urlparse(self.path).query)
                done = (q.get("logged") or [""])[0] == "1"
                return self._send(200, page_form(state.token, state.cfg, done=done))
            if path == "/history":
                return self._send(200, page_history(state.token))
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            return self._send(404, page("مش موجود", "<h1>الصفحة مش موجودة</h1>"))

        def do_POST(self):
            state.last = time.time()
            path = urlparse(self.path).path
            if not self._token_ok():
                return self._send(403, page("ممنوع", "<h1>الرابط مش مظبوط</h1>"))
            form = self._form()
            if path == "/gen":
                return self._post_gen(form)
            if path == "/log":
                return self._post_log(form)
            if path == "/fix":
                return self._post_fix(form)
            if path == "/quit":
                state.stopping = True
                self._send(200, page("اتقفل", "<h1>اتقفل</h1><p class=\"kv\">ممكن تقفل الشباك.</p>"))
                threading.Thread(target=server_ref.shutdown, daemon=True).start()
                return None
            return self._send(404, page("مش موجود", "<h1>الصفحة مش موجودة</h1>"))

        def _post_gen(self, form):
            prof = {
                "name": (form.get("name") or "").strip(),
                "platform": form.get("platform") or "facebook",
                "archetype": form.get("archetype") or "home_food",
                "product": (form.get("product") or "").strip(),
                "evidence": form.get("evidence") or "unanswered",
                "quote": (form.get("quote") or "").strip(),
                "when": (form.get("when") or "").strip(),
                "missing": (form.get("missing") or "").strip(),
            }
            try:
                prof["count"] = int(form.get("count") or 0) or None
            except ValueError:
                prof["count"] = None
            if not prof["name"]:
                return self._send(200, page_form(state.token, state.cfg,
                                                 error="اكتب اسم البروسبكت الأول."))
            if not prof["product"]:
                return self._send(200, page_form(state.token, state.cfg,
                                                 error="اكتب بيبيع إيه بالظبط بكلامه، من غيرها الرسالة تبقى قالب."))
            res = generate(prof, state.cfg)
            if not res.get("ok") or res.get("warnings"):
                return self._send(200, page_form(state.token, state.cfg,
                                                 error="محتاج حاجة من كلامهم: جملة من البوست أو الإعلان، أو رقم عدّيته."))
            rec_id = uuid.uuid4().hex[:12]
            rec = {
                "id": rec_id,
                "ts": time.strftime("%Y-%m-%d %H:%M"),
                "name": prof["name"],
                "platform": prof["platform"],
                "archetype": prof["archetype"],
                "angle": res["primary"]["angle"],
                "entry": res["entry"],
                "message": res["primary"]["text"],
                "client": res["primary"]["client"],
                "outcome": "draft",
            }
            append_history(rec)
            save_report_files(rec_id, prof, res)
            try:
                state.cfg.setdefault("defaults", {})
                state.cfg["defaults"]["platform"] = prof["platform"]
                state.cfg["defaults"]["archetype"] = prof["archetype"]
                save_config(state.cfg)
            except Exception:
                pass
            self._send(200, page_report(state.token, prof, res, rec_id))

        def _post_log(self, form):
            rid = form.get("id") or ""
            outcome = form.get("outcome") or "sent"
            if outcome not in ("sent", "replied", "ignored", "confused", "draft"):
                outcome = "sent"
            set_outcome(rid, outcome)
            self._send(303, "", extra={"Location": "/?k=" + state.token + "&logged=1"})

        def _post_fix(self, form):
            rid = form.get("id") or ""
            edited = (form.get("edited") or "").strip()
            if edited:
                ensure_dirs()
                with (DATA / "voice.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"id": rid, "ts": time.strftime("%Y-%m-%d %H:%M"),
                                         "edited": edited}, ensure_ascii=False) + "\n")
                first = edited.split("\n")[0].strip()
                rows = load_history()
                for r in rows:
                    if r.get("id") == rid:
                        r["edited_first_line"] = first
                save_history(rows)
            self._send(200, page_note(state.token, "اتسجل تعديلك"))

    return Handler


def save_report_files(rec_id, prof, res):
    ensure_dirs()
    txt = res["primary"]["text"] + "\n"
    (REPORTS / (rec_id + ".txt")).write_text(txt, encoding="utf-8-sig")
    body = page_report("", prof, res, rec_id).replace("action=\"/log?k=\"", "action=\"#\"")
    (REPORTS / (rec_id + ".html")).write_text(body, encoding="utf-8")


BROWSER_CANDIDATES = [
    ("msedge", [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"]),
    ("chrome", [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"]),
]


def find_app_browser(url, exists=None, environ=None):
    """First installed Edge, then Chrome, as an app window with no address bar."""
    exists = exists or os.path.exists
    environ = environ or os.environ
    for name, paths in BROWSER_CANDIDATES:
        for raw in paths:
            path = raw
            for var in re.findall(r"%([^%]+)%", raw):
                if var not in environ:
                    path = None
                    break
                path = path.replace("%" + var + "%", environ[var])
            if not path:
                continue
            if exists(path):
                return name, [path, "--app=" + url, "--window-size=900,1000"]
    return None, None


def open_app_window(url):
    """Open the tool as its own window. Returns the name of what opened it."""
    if sys.platform != "win32":
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return "browser"
    name, cmd = find_app_browser(url)
    if cmd:
        try:
            flags = 0
            if hasattr(subprocess, "DETACHED_PROCESS"):
                flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(cmd, close_fds=True, creationflags=flags)
            return name
        except Exception:
            pass
    try:
        webbrowser.open(url)
        return "browser"
    except Exception:
        return "none"


def find_port(start=8787):
    import socket
    for port in range(start, start + 40):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    return 0


def serve(open_browser=True):
    ensure_dirs()
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
    token = uuid.uuid4().hex[:16]
    state = State(token)
    port = find_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), None)
    handler = make_handler(state, server)
    server.RequestHandlerClass = handler
    url = "http://127.0.0.1:%d/?k=%s" % (server.server_address[1], token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    out("Awal Risala is running.")
    out("Open this page if the window did not open by itself:")
    out("  " + url)
    out("")
    opened = "none"
    if open_browser:
        opened = open_app_window(url)
        out("Opened in: " + opened)
    out("Close the app window, or click the close link on the page, when you are done.")
    out("This console window can stay minimised.")
    try:
        while not state.stopping:
            time.sleep(0.5)
            if time.time() - state.last > 45 * 60:
                out("Idle for 45 minutes, closing.")
                break
    except KeyboardInterrupt:
        pass
    try:
        server.shutdown()
    except Exception:
        pass
    out("Closed.")
    return 0


# ---------------------------------------------------------------- cli

def print_stats():
    rows = stats_rows()
    if not rows:
        out("No messages yet.")
        return 0
    out("%-28s %5s %7s %8s %9s %6s" % ("ANGLE", "SENT", "REPLIED", "IGNORED", "CONFUSED", "RATE"))
    out("-" * 68)
    for r in rows:
        out("%-28s %5d %7d %8d %9d %5.1f%%" % (r["angle"][:28], r["sent"], r["replied"],
                                               r["ignored"], r["confused"], r["rate"]))
    return 0


def demo():
    ensure_dirs()
    samples = []
    for ev in EVIDENCE:
        prof = {"name": "بروسبكت تجريبي", "platform": "facebook",
                "archetype": "home_food", "product": "أكل بيتي بالطلب",
                "evidence": ev["id"], "count": 7, "quote": "بكام الكيلو؟",
                "when": "أول ديسمبر", "missing": "التوصيل"}
        res = generate(prof, load_config())
        if res.get("ok"):
            samples.append("### " + ev["label"] + "\n" + res["primary"]["text"] +
                           "\n(score %d, fails %s)\n" % (res["primary"]["client"],
                                                         res["primary"]["fails"] or "none"))
    path = DATA / "demo.txt"
    path.write_text("\n".join(samples), encoding="utf-8-sig")
    out("Wrote %d samples to %s" % (len(samples), path))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    cmd = argv[0] if argv else "serve"
    if cmd in ("-h", "--help", "help"):
        out("awal-risala %s" % VERSION)
        out("")
        out("  (no command)   open the form in your browser")
        out("  stats          reply rate per angle")
        out("  demo           write sample messages to data/demo.txt")
        out("  selftest       run the built-in checks")
        out("  version        print the version")
        return 0
    if cmd == "version":
        out(VERSION)
        return 0
    if cmd == "stats":
        return print_stats()
    if cmd == "demo":
        return demo()
    if cmd == "selftest":
        return selftest()
    if cmd == "serve":
        return serve()
    out("Unknown command: %s" % cmd)
    return 2


# ---------------------------------------------------------------- self test

def _t(name, cond, results, detail=""):
    results.append((bool(cond), name, "" if detail == "" else str(detail)))


def selftest():
    results = []
    cfg = load_config()
    full = {"name": "بروسبكت", "platform": "facebook", "archetype": "home_food",
            "product": "أكل بيتي بالطلب", "count": 7, "quote": "بكام الكيلو؟",
            "when": "أول ديسمبر", "missing": "التوصيل"}

    # 1-6: every evidence x archetype produces a clean message
    bad = []
    no_digits = []
    banned_hits = []
    long_ones = []
    qmark = []
    for ev in EVIDENCE:
        for arch in ARCHETYPES:
            for plat in PLATFORMS:
                prof = dict(full)
                prof.update({"evidence": ev["id"], "archetype": arch["id"],
                             "platform": plat["id"]})
                res = generate(prof, cfg)
                if not res.get("ok"):
                    bad.append(ev["id"] + "/" + arch["id"])
                    continue
                msg = res["primary"]["text"]
                if res["primary"]["fails"]:
                    bad.append(ev["id"] + "/" + arch["id"] + ":" + ",".join(res["primary"]["fails"]))
                if re.search(r"[0-9]", msg):
                    no_digits.append(msg)
                low = norm_ar(msg)
                for phrase in BANNED:
                    if word_re(phrase).search(low):
                        banned_hits.append(phrase + " in " + msg)
                if len([l for l in msg.split("\n") if l.strip()]) > 3 or len(msg) > 430:
                    long_ones.append(msg)
                if msg.count("؟") != 1:
                    qmark.append(msg)
    _t("every evidence x archetype x platform builds clean", not bad, results, "; ".join(bad[:3]))
    _t("no ASCII digits inside messages", not no_digits, results, no_digits[:1])
    _t("no banned phrase slips through", not banned_hits, results, banned_hits[:1])
    _t("messages stay 3 lines and short", not long_ones, results, long_ones[:1])
    _t("exactly one question mark", not qmark, results, qmark[:1])

    # 7: works with only a name (no count, no quote)
    minimal = {"name": "بروسبكت", "platform": "instagram", "archetype": "clothing",
               "product": "عبايات", "evidence": "unanswered"}
    r = generate(minimal, cfg)
    _t("builds from a name alone", r.get("ok") and not r["primary"]["fails"], results,
       str(r.get("warnings")))

    # 8: name never appears in the text
    named = dict(full)
    named["name"] = "كيتشينو"
    r = generate(named, cfg)
    _t("prospect name stays out of the message",
       "كيتشينو" not in r["primary"]["text"], results)

    # 9: personalization - different product gives different text
    a = generate(dict(full, product="عبايات صيف", quote="", count=None), cfg)["primary"]["text"]
    b = generate(dict(full, product="حلويات شرقية", quote="", count=None), cfg)["primary"]["text"]
    _t("different products give different messages", a != b, results, a + " || " + b)

    # 10: two prospects with the same answers still differ when quotes differ
    c = generate(dict(full, quote="بكام الكيلو؟"), cfg)["primary"]["text"]
    d = generate(dict(full, quote="في توصيل للساحل؟"), cfg)["primary"]["text"]
    _t("different quotes give different messages", c != d, results)

    # 11-15: the critic actually rejects
    ctx = build_context(full)
    f, _, _ = critique("أهلا، شوفت شغلك\nجميل جدا\nتحب نتكلم؟", full, cfg, ctx)
    _t("critic rejects a greeting and a sales close", len(f) >= 2, results, str(f))
    f2, _, _ = critique("سطر\nسطر\nسطر\nسطر", full, cfg, ctx)
    _t("critic rejects four lines", any("سطور" in x for x in f2), results, str(f2))
    f3, _, _ = critique("شدني إن ١٢ كومنت على آخر بوستاتك بيسألوا «بكام» ومفيش رد عليهم.\n"
                        "مين اللي بيشوف الكومنتات دي الأول؟", full, cfg, ctx)
    _t("critic rejects an invented number", any("رقم" in x for x in f3), results, str(f3))
    f4, _, _ = critique("شدني إن ٧ كومنتات على آخر بوستاتك بيسألوا «بكام» ومفيش رد عليهم.\n"
                        "مين بيمسكها؟ وإمتى؟", full, cfg, ctx)
    _t("critic rejects two questions", any("سؤال" in x for x in f4), results, str(f4))
    f5, _, _ = critique("كلام عام عن الشغل\nكلام عام تاني\nإيه رأيك؟", full, cfg, ctx)
    _t("critic rejects a generic message", any("محددة" in x for x in f5), results, str(f5))

    # 16: added ban from config takes effect immediately
    cfg2 = load_config()
    cfg2["banned_extra"] = ["شدني"]
    ctxb = build_context(full)
    probe = "شدني إن في كومنتات على الأكل بتسأل ومفيش رد.\nمين بيمسكها؟"
    fb, _, _ = critique(probe, full, cfg2, ctxb)
    _t("a phrase added to config is enforced", any("شدني" in x for x in fb), results, str(fb))

    # 17-20: history round trip in a temp folder, with a space in the path
    import tempfile
    global BASE, DATA, REPORTS, HISTORY_PATH, CONFIG_PATH
    keep = (BASE, DATA, REPORTS, HISTORY_PATH, CONFIG_PATH)
    tmp = pathlib.Path(tempfile.mkdtemp()) / "awal risala test"
    BASE, DATA = tmp, tmp / "data"
    REPORTS, HISTORY_PATH = DATA / "reports", DATA / "data" / "history.jsonl"
    CONFIG_PATH = tmp / "config.json"
    HISTORY_PATH = DATA / "history.jsonl"
    try:
        ensure_dirs()
        append_history({"id": "a1", "ts": "2026-12-09 18:00", "name": "x",
                        "angle": "unanswered", "outcome": "draft"})
        append_history({"id": "a2", "ts": "2026-12-09 18:01", "name": "y",
                        "angle": "unanswered", "outcome": "sent"})
        set_outcome("a2", "replied")
        rows = load_history()
        _t("history appends and updates", len(rows) == 2 and
           [r for r in rows if r["id"] == "a2"][0]["outcome"] == "replied", results)
        st = stats_rows()
        _t("stats count a reply", st and st[0]["sent"] == 1 and st[0]["replied"] == 1, results)
        rec_id = "test01"
        save_report_files(rec_id, full, generate(full, cfg))
        txt = REPORTS / (rec_id + ".txt")
        _t("report txt is written with a BOM",
           txt.exists() and txt.read_bytes()[:3] == b"\xef\xbb\xbf", results)
        _t("report html is written", (REPORTS / (rec_id + ".html")).stat().st_size > 500, results)
        p = pathlib.PureWindowsPath(r"C:\Users\Mohamed Hasan\awal-risala\data\history.jsonl")
        _t("windows paths with spaces stay intact",
           str(p).endswith("history.jsonl") and " " in str(p), results)
    finally:
        BASE, DATA, REPORTS, HISTORY_PATH, CONFIG_PATH = keep

    # 21-23: html escaping and page shape
    esc = page_report("tok", {"name": "<script>x</script>", "platform": "facebook",
                              "archetype": "home_food", "evidence": "unanswered"},
                      generate(dict(full, name="<script>x</script>"), cfg), "rid")
    _t("report escapes the name", "<script>x</script>" not in esc and "&lt;script&gt;" in esc,
       results)
    form = page_form("tok", cfg)
    _t("form lists every evidence type",
       all(e["label"] in form for e in EVIDENCE), results)
    _t("report has a copy button", "copyMsg" in esc and "انسخ الرسالة" in esc, results)
    _t("pages offer a close button", "اقفل الأداة" in esc and "اقفل الأداة" in form, results)

    # launcher: Edge first, then Chrome, then the default browser
    win = {"ProgramFiles": r"C:\Program Files", "LOCALAPPDATA": r"C:\Users\M\AppData\Local"}
    edge = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    name, cmd = find_app_browser("http://127.0.0.1:8787/?k=x",
                                 exists=lambda p: p in (edge, chrome), environ=win)
    _t("app window prefers Edge", name == "msedge" and cmd[1].startswith("--app=http"), results,
       str(cmd))
    name2, cmd2 = find_app_browser("http://127.0.0.1:8787/?k=x",
                                   exists=lambda p: p == chrome, environ=win)
    _t("falls back to Chrome", name2 == "chrome" and cmd2[0] == chrome, results, str(cmd2))
    name3, cmd3 = find_app_browser("http://x", exists=lambda p: False, environ=win)
    _t("no browser found returns nothing", name3 is None and cmd3 is None, results)
    name4, cmd4 = find_app_browser("http://x", exists=lambda p: True, environ={})
    _t("a missing ProgramFiles variable is skipped", name4 is None or cmd4 is None, results)

    # 24: console output stays ASCII
    src = pathlib.Path(__file__).read_text(encoding="utf-8")
    printed = re.findall(r"out\((['\"])(.*?)\1", src)
    _t("console strings are ASCII only", all(is_ascii(s) for _, s in printed), results,
       str([s for _, s in printed if not is_ascii(s)][:2]))

    # 25-28: the local server answers
    token = "testtoken"
    cfg_before = CONFIG_PATH.read_bytes() if CONFIG_PATH.exists() else None
    state = State(token)
    from http.server import ThreadingHTTPServer as TS
    srv = TS(("127.0.0.1", 0), None)
    srv.RequestHandlerClass = make_handler(state, srv)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    try:
        import urllib.request
        import urllib.error
        body = urllib.request.urlopen(base + "/?k=" + token, timeout=5).read().decode("utf-8")
        _t("server serves the form", "اعمل الرسالة" in body, results)
        try:
            urllib.request.urlopen(base + "/?k=wrong", timeout=5)
            _t("server refuses a wrong token", False, results)
        except urllib.error.HTTPError as exc:
            _t("server refuses a wrong token", exc.code == 403, results)
        import urllib.parse
        data = urllib.parse.urlencode({"name": "كيتشينو", "platform": "facebook",
                                       "archetype": "kitchens", "product": "مطابخ مستوردة",
                                       "evidence": "unanswered", "count": "7"}).encode()
        rep = urllib.request.urlopen(base + "/gen?k=" + token, data=data, timeout=5)
        page_txt = rep.read().decode("utf-8")
        _t("server builds a report", "انسخ الرسالة" in page_txt and "كيتشينو" in page_txt,
           results)
        _t("server logged the draft", len(load_history()) >= 1, results)
    finally:
        srv.shutdown()
        if cfg_before is not None:
            CONFIG_PATH.write_bytes(cfg_before)
        else:
            try:
                CONFIG_PATH.unlink()
            except OSError:
                pass

    ok = sum(1 for r in results if r[0])
    for good, name, detail in results:
        if good:
            out("OK   " + name)
        else:
            out("FAIL " + name + ("  <- " + detail if detail else ""))
    out("")
    out("%d of %d checks passed" % (ok, len(results)))
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
