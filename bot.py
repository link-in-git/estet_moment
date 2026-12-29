import requests
import time
import random
import os
import sys
import base64
import io
import json
import re
import unicodedata
from difflib import SequenceMatcher
from PIL import Image

# ================= НАСТРОЙКИ (ТОЛЬКО VK + ИИ, КАНАЛ «ЭСТЕТИКА МОМЕНТА») =================
VK_TOKEN = os.getenv("VK_TOKEN", "")
VK_GROUP_TOKEN = os.getenv("VK_GROUP_TOKEN", "")
VK_GROUP_ID = os.getenv("VK_GROUP_ID", "")
VK_API_VERSION = "5.199"

CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "")
CF_API_TOKEN = os.getenv("CF_API_TOKEN", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_PROXY = os.getenv("GEMINI_PROXY", "")

GEMINI_MODELS = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
IMAGE_ENGINE = os.getenv("IMAGE_ENGINE", "gemini")

USED_TOPICS_FILE = os.getenv("USED_TOPICS_FILE", "used_topics.json")
MAX_USED_TOPICS = 1000

GARBLE_RE = re.compile(r"[̀-ͯᴀ-퟿​-‏﻿­]")
LINE_SEPS = (" ", " ", "", "")
HYPHEN_VARIANTS = ("‐", "‑", "‒", "–", "—", "―", "﹘", "﹣", "－", "­")
EMOJI_CHARS = r"\U0001F000-\U0001FAFF☀-➿⬀-⯿"

AESTHETICS_SPARKS = [
    "город и улицы", "природа и ландшафт", "интерьеры и комнаты",
    "транспорт и дороги", "времена суток", "сезоны и погода",
    "вода и отражения", "свет и тени", "места встречи и расставания",
    "одиночество в толпе", "окна и пороги", "крыши и высота",
    "побережье и горизонт", "лес и тропы", "дождь и после дождя",
    "ночь и неон", "утро и тишина", "старые вещи и фактуры",
    "запахи и память", "звуки города",
]

PROMPT = """
Ты — автор атмосферных постов канала «Эстетика момента».
ШАГ 1: НАЙДИ ТЕМУ САМ, ВО ВСЕЙ ШИРОТЕ ТЕМАТИКИ. Списки — лишь примеры и искры, НЕ ограничение. ОДНА сцена на пост.
ШАГ 2: ПОСТ.
1. Очень короткий текст (1-3 предложения, до 180 симв): ностальгия/уют/меланхолия. ОДИН сенсорный деталь.
2. Финал: простой вопрос (отдельная строка).
3. ЗАГОЛОВОК до 30 символов (служебный, для истории; на картинку НЕ наносится).
4. ПРОМПТ на АНГЛИЙСКОМ: начни с 'Traditional oil painting on canvas, visible brushstrokes, palette knife texture, impasto,' затем КРАТКО (до 25 слов) сцену. Мазок и фактура масла. Цвета любые. НЕ smooth/flat/vector/airbrush/photo/3d, без текста.
Формат строго (без вступлений, без markdown, без звёздочек и решёток):
ТЕМА: [5-10 слов]
ЗАГОЛОВОК: [...]
ТЕКСТ: [короткий текст + вопрос]
ПРОМПТ: [англ. сцена маслом]
"""

FALLBACK_PROMPT = """
Напиши очень короткий атмосферный пост для канала «Эстетика момента»: одна узнаваемая сцена
(дождь за окном, утренний свет на кухне, пустой вагон, запах старых книг и т.п.), 1-2 предложения до 180 симв,
один сенсорный деталь, ностальгия/уют/меланхолия. Финал: простой вопрос отдельной строкой.
ЗАГОЛОВОК до 30 символов (служебный). ПРОМПТ англ. до 25 слов, начни с
'Traditional oil painting on canvas, visible brushstrokes, palette knife texture, impasto,'; без текста.
Формат строго:
ТЕМА: [...]
ЗАГОЛОВОК: [...]
ТЕКСТ: [...]
ПРОМПТ: [...]
"""

PROOFREAD_PROMPT = """
Ты — корректор. Заголовок: {headline}
Исправь ВСЕ опечатки и орфографические ошибки; каждое слово — реальное русское слово в правильной форме.
Сохрани смысл и длину до 40 символов. Если ошибок нет — верни без изменений.
Верни ТОЛЬКО одну строку заголовка.
"""

STYLE_PREFIX = "Traditional oil painting on canvas, visible brushstrokes, palette knife texture, impasto. "
OIL_SUFFIX = (
    ", traditional oil painting on canvas, visible brushstrokes and palette knife texture, "
    "impasto paint ridges catching light, linen canvas showing through, painterly not photographic, "
    "any color palette (free choice of colors), "
    "no smooth surfaces, no flat shading, no vector, no airbrush, no photorealism, no 3d, "
    "no artifacts, no deformed anatomy, no text, no letters, no watermark"
)


# =====================================================
# 0. САНИТАР + ФОРМАТИРОВАНИЕ ДЛЯ VK
# =====================================================
def _fix_tofu_emoji(s):
    repl = {
        "🪞": "🖼️", "🪟": "🖼️", "🫀": "❤️", "🫁": "💨",
        "🫂": "🤗", "🫧": "💭", "🫠": "😅", "🫣": "🙈",
        "🫤": "😕", "🫥": "😶", "🫨": "😵",
    }
    for k, v in repl.items():
        s = s.replace(k, v)
    s = re.sub(r"[\U0001FA70-\U0001FAFF]", "", s or "")
    return s.replace("️", "")


def _clean(s):
    s = _fix_tofu_emoji(s or "")
    s = s.replace("**", "").replace("*", "").replace("#", "").replace("`", "")
    for ls in LINE_SEPS:
        if ls:
            s = s.replace(ls, "\n")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    for h in HYPHEN_VARIANTS:
        if h:
            s = s.replace(h, "-")
    s = unicodedata.normalize("NFKC", s)
    s = "".join(
        ch for ch in s
        if unicodedata.category(ch) not in ("Mn", "Cf", "Co")
        and not (0x1D00 <= ord(ch) <= 0x1D7F)
    )
    return "\n".join(ln.strip() for ln in s.split("\n")).strip()


def format_post(text):
    text = _fix_tofu_emoji(text or "")
    for ls in LINE_SEPS:
        if ls:
            text = text.replace(ls, "\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for h in HYPHEN_VARIANTS:
        if h:
            text = text.replace(h, "-")

    text = re.sub(r"([а-яёa-z,;:])-\s*\n+\s*([а-яёa-z])", r"\1-\2", text, flags=re.I)
    text = re.sub(r"([а-яёa-z,;:])\s*\n+\s*-([а-яёa-z])", r"\1-\2", text, flags=re.I)

    text = re.sub(rf"(?<=[.!?…])\s+([{EMOJI_CHARS}])", r"\n\n\1", text)
    text = re.sub(rf"[ \t]+([{EMOJI_CHARS}])", r"\n\n\1", text)
    text = re.sub(rf"(?<!\n)([{EMOJI_CHARS}])", r"\n\n\1", text)

    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    blocks = []
    for ln in lines:
        if not blocks:
            blocks.append(ln)
            continue
        prev = blocks[-1]
        if re.match(rf"^([{EMOJI_CHARS}])", ln):
            blocks.append(ln)
        elif prev.startswith("📌") or re.match(r"^(?:❌|✅)\s*Сохрани", prev):
            blocks.append(ln)
        elif ln[:1].islower() and not prev.endswith((".", "!", "?", "…", ":")):
            blocks[-1] = prev + " " + ln
        elif ln.startswith("-"):
            blocks[-1] = prev + ln
        else:
            blocks.append(ln)

    text = "\n\n".join(blocks)
    text = re.sub(r"(?<=[а-яёa-z])-(?=[а-яёa-z])", "‑", text, flags=re.I)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def final_text(t):
    t = t or ""
    for ls in LINE_SEPS:
        if ls:
            t = t.replace(ls, "\n")
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"([а-яёa-z,;:])\s*\n+\s*-\s*([а-яёa-z])", r"\1-\2", t, flags=re.I)
    t = re.sub(r"([а-яёa-z,;:])-\s*\n+\s*([а-яёa-z])", r"\1-\2", t, flags=re.I)
    t = re.sub(r"(?<=[а-яёa-z])-(?=[а-яёa-z])", "‑", t, flags=re.I)
    return t


# =====================================================
# 1. ИСТОРИЯ + ДЕДУП (окно 60, пороги ослаблены)
# =====================================================
STOPWORDS = {
    "для","или","при","без","под","над","про","что","как","это","тот","эта","эти",
    "все","всё","еще","ещё","уже","если","когда","чтобы","тоже","только","себя",
    "свой","своя","свои","они","она","оно","его","вам","вас","нам","нас","так",
    "там","тут","чем","тем","кто","кого","кому","был","была","было","были","быть",
    "есть","нет","очень","много","мало","более","менее","самый","самая","самое","самые",
    "может","могут","нужно","надо","просто","всегда","никогда","иногда","часто",
    "редко","почему","зачем","откуда","куда","какой","какая","какое","какие","такой",
    "такая","такое","такие","этот","этого","этому","этом","этой","эту","который",
    "которая","которое","которые","которого","которой","которым","которых","человек",
    "человека","человеку","человеком","люди","людей","людям","людьми","людях"
}

GENERIC_STEMS = {
    "тайн", "загад", "загадк", "феном", "явлен", "истор", "почем", "зачем",
    "мозг", "психол", "механ", "эффект", "причин", "люд", "человек", "жизн",
    "факт", "секрет", "скрыт", "необъясн", "объясн", "удивител", "момент"
}

RU_ENDINGS = (
    "иями","ями","ами","иях","ях","ах","иям","ям","ам","ием","ем","ом","им","ым",
    "ого","его","ому","ему","ых","их","ую","юю","ая","яя","ое","ее","ые","ие",
    "ый","ий","ой","ей","ию","ия","ии","ие","ть","ти","ит","ет","ут","ют",
    "ат","ят","ать","ять","ить","ешь","ишь","ете","ите","ал","ял","ил","ел","ала",
    "яла","ила","ела","али","яли","или","ели","ться","тся","ется","ится","ание",
    "ение","ания","ения","аний","ений","ностью","ности","ность","ства","ство",
    "изация","ация","яция","овать","ировать","изм","ист","ова","ево"
)


def _stem_word(w):
    w = w.lower().replace("ё", "е")
    for suf in RU_ENDINGS:
        if len(w) - len(suf) >= 3 and w.endswith(suf):
            w = w[:-len(suf)]
            break
    for suf in ("а","я","ы","и","е","у","ю","о","ь","й"):
        if len(w) >= 4 and w.endswith(suf):
            w = w[:-1]
            break
    return w[:6]


def _all_stem_tokens(s):
    words = re.findall(r"[а-яёa-z]{3,}", (s or "").lower())
    return {_stem_word(w) for w in words if w not in STOPWORDS}


def _key_tokens(s):
    toks = _all_stem_tokens(s)
    key = {t for t in toks if t not in GENERIC_STEMS}
    return key if key else toks


def _norm_sorted_str(s):
    return " ".join(sorted(_key_tokens(s)))


def _fp_of(theme, headline):
    return sorted(_key_tokens(f"{theme} {headline}"))


def load_history():
    if os.path.exists(USED_TOPICS_FILE):
        try:
            with open(USED_TOPICS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            out = []
            if isinstance(data, list):
                for d in data:
                    if isinstance(d, dict):
                        d["fp"] = _fp_of(d.get("theme", ""), d.get("headline", ""))
                        out.append(d)
                    elif isinstance(d, str):
                        out.append({"theme": d, "headline": "", "fp": _fp_of(d, "")})
            return out
        except Exception:
            pass
    return []


def save_history(lst):
    try:
        with open(USED_TOPICS_FILE, "w", encoding="utf-8") as f:
            json.dump(lst[-MAX_USED_TOPICS:], f, ensure_ascii=False)
    except Exception:
        pass


HISTORY = load_history()
USED_SET = {
    " ".join(d.get("theme", "").lower().split()).strip().rstrip(".,!?;:")
    for d in HISTORY
}


def too_similar(theme, headline):
    nh = (headline or "").strip().lower()
    if nh and any(nh == d.get("headline", "").strip().lower() for d in HISTORY):
        return True
    nt = _key_tokens(f"{theme} {headline}")
    if not nt:
        return True
    n_norm = _norm_sorted_str(f"{theme} {headline}")
    n_theme_norm = _norm_sorted_str(theme)
    for d in HISTORY[-60:]:
        d_theme = d.get("theme", "")
        d_head = d.get("headline", "")
        ot = set(d.get("fp") or []) or _key_tokens(f"{d_theme} {d_head}")
        if not ot:
            continue
        inter = len(nt & ot)
        min_len = min(len(nt), len(ot))
        contain = inter / min_len
        jaccard = inter / len(nt | ot)
        if min_len <= 2:
            if inter >= 1 and contain >= 0.99:
                return True
        else:
            if contain >= 0.80 or jaccard >= 0.65:
                return True
        d_norm = _norm_sorted_str(f"{d_theme} {d_head}")
        if n_norm and d_norm and SequenceMatcher(None, n_norm, d_norm).ratio() >= 0.88:
            return True
        d_theme_norm = _norm_sorted_str(d_theme)
        if n_theme_norm and d_theme_norm and SequenceMatcher(None, n_theme_norm, d_theme_norm).ratio() >= 0.86:
            return True
    return False


def build_history_block(limit=60):
    items = []
    for d in HISTORY[-limit:]:
        th = (d.get("theme") or "").strip()
        hd = (d.get("headline") or "").strip()
        if th or hd:
            items.append(f"- {th}" + (f" | {hd}" if hd else ""))
    if not items:
        return ""
    return (
        "\nУЖЕ ОПУБЛИКОВАНО (НЕ ПОВТОРЯЙ эти сцены/темы и не пиши их перефразы):\n"
        + "\n".join(items) + "\n"
    )


def variety_block():
    spark = random.choice(AESTHETICS_SPARKS)
    recent = [d.get("theme", "") for d in HISTORY[-10:]]
    return (
        f"\n\nСЛУЧАЙНАЯ ИСКРА ДЛЯ ВДОХНОВЕНИЯ (НЕ ограничение, можно полностью её игнорировать): {spark}.\n"
        "СВОБОДА ТЕМ: придумывай ЛЮБУЮ атмосферную сцену, даже вне списков.\n"
        "АНТИ-ПОВТОР: тема, сцена и ЗАГОЛОВОК должны быть принципиально другими, чем в недавних ниже.\n"
        f"НЕ ПОВТОРЯЙ недавние темы и близкие варианты: {'; '.join(recent)}\n"
    )


# =====================================================
# 2. GEMINI (ТЕКСТ) — backoff на 429
# =====================================================
def _extract(response, marker, next_markers, clean=True):
    i = response.find(marker)
    if i == -1:
        return ""
    start = i + len(marker)
    ends = [response.find(m, start) for m in next_markers]
    ends = [e for e in ends if e != -1]
    end = min(ends) if ends else len(response)
    seg = response[start:end]
    return _clean(seg) if clean else seg.strip()


def _gemini_session():
    sess = requests.Session()
    sess.headers.update({"x-goog-api-key": GEMINI_API_KEY})
    if GEMINI_PROXY:
        sess.proxies = {"http": GEMINI_PROXY, "https": GEMINI_PROXY}
    return sess


def _gemini_call(model, prompt, sess, temp=0.8):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    gen_cfg = {"temperature": temp, "maxOutputTokens": 4096}
    if "2.5" in model:
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
    r = sess.post(url, json=body, timeout=(15, 120))
    if r.status_code == 400 and "thinkingConfig" in body["generationConfig"]:
        body["generationConfig"].pop("thinkingConfig", None)
        r = sess.post(url, json=body, timeout=(15, 120))
    return r


def _ask_once(prompt, temp=0.8):
    sess = _gemini_session()
    for model in GEMINI_MODELS:
        for attempt in range(1, 3):
            try:
                r = _gemini_call(model, prompt, sess, temp)
            except requests.exceptions.Timeout:
                print(f"    ⚠️ {model}: таймаут, след. модель...")
                break
            if r.status_code == 404:
                break
            if r.status_code == 429:
                wait = 15 + attempt * 10
                print(f"    ⚠️ {model}: 429, жду {wait}с (попытка {attempt}/2)...")
                time.sleep(wait)
                continue
            if r.status_code == 503:
                time.sleep(8)
                continue
            if r.status_code != 200:
                print(f"    ❌ {model} HTTP {r.status_code}: {r.text[:150]}")
                break
            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                break
            cand = cands[0]
            if cand.get("finishReason", "") in ("MAX_TOKENS", "SAFETY", "RECITATION"):
                break
            parts = cand.get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if text:
                return text
            break
    return ""


def _is_complete_text(text):
    t = (text or "").strip()
    if len(t) < 30:
        return False
    t_check = re.sub(rf"[{EMOJI_CHARS}\s]+$", "", t)
    if not t_check:
        return False
    if re.search(r"[а-яёa-z0-9]$", t_check, flags=re.I):
        return False
    if not re.search(r"[.!?…]", t_check[-5:]):
        return False
    return True


def proofread_headline(headline):
    cur = headline
    for _ in range(2):
        try:
            out = _clean(_ask_once(PROOFREAD_PROMPT.format(headline=cur), 0.2))
            out = out.split("\n")[0].strip().strip('"«»')
            if not out or len(out) > 45:
                break
            if out == cur:
                return cur
            cur = out
        except Exception:
            break
    return cur


# =====================================================
# 3. ГЕНЕРАЦИЯ ПОСТА
# =====================================================
def _try_prompt(prompt, attempts, tag):
    for attempt in range(1, attempts + 1):
        try:
            response = _ask_once(prompt)
            if not response:
                print(f"    ⚠️ {tag} попытка {attempt}: модель не ответила")
                time.sleep(2 * attempt)
                continue
            raw_text = _extract(response, "ТЕКСТ:", ["ПРОМПТ:"], clean=False)
            if len(GARBLE_RE.findall(raw_text)) > 10:
                print(f"    ⚠️ {tag} попытка {attempt}: сильное искажение символов")
                continue
            theme = _extract(response, "ТЕМА:", ["ЗАГОЛОВОК:", "ТЕКСТ:", "ПРОМПТ:"])
            headline = _extract(response, "ЗАГОЛОВОК:", ["ТЕКСТ:", "ПРОМПТ:"])
            text = _clean(raw_text)
            if not theme or not text:
                print(f"    ⚠️ {tag} попытка {attempt}: неполный формат")
                continue
            if not _is_complete_text(text):
                print(f"    ⚠️ {tag} попытка {attempt}: текст оборван/короткий (len={len(text)})")
                continue
            img_prompt = _extract(response, "ПРОМПТ:", [])
            if not img_prompt:
                img_prompt = f"{theme}, {headline}"
            headline = proofread_headline(headline)
            norm = " ".join(theme.lower().split()).strip().rstrip(".,!?;:")
            if norm in USED_SET or too_similar(theme, headline):
                print(f"    ⚠️ {tag} попытка {attempt}: повтор/перефраз ({theme!r})")
                continue
            fp = _fp_of(theme, headline)
            HISTORY.append({"theme": norm, "headline": headline, "fp": fp})
            USED_SET.add(norm)
            save_history(HISTORY)
            print(f"✅ Пост готов! Тема: «{theme}» (заголовок служебный, не на картинке)")
            return headline, text, img_prompt
        except Exception as e:
            print(f"❌ {tag} ошибка (попытка {attempt}): {e}")
            time.sleep(2 * attempt)
    return "", "", ""


def generate_post():
    print(f"\n[{time.strftime('%H:%M:%S')}] Эстетика момента, генерирую (в базе {len(HISTORY)} тем)")
    h, t, p = _try_prompt(PROMPT + variety_block() + build_history_block(60), 4, "основной")
    if not t:
        print("    ⚠️ Основной промпт не дал поста — пробую запасной...")
        h, t, p = _try_prompt(FALLBACK_PROMPT + build_history_block(60), 2, "запасной")
    return h, t, p


# =====================================================
# 4. КАРТИНКИ (БЕЗ НАДПИСЕЙ, урезанные ретраи)
# =====================================================
def _final_prompt(prompt):
    return f"{STYLE_PREFIX}{prompt}{OIL_SUFFIX}"


def generate_image_gemini(prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_IMAGE_MODEL}:generateContent"
    sess = _gemini_session()
    for attempt in range(1, 3):
        try:
            r = sess.post(url, json={"contents": [{"parts": [{"text": _final_prompt(prompt)}]}]},
                          timeout=(15, 120))
            if r.status_code in (429, 503):
                print(f"    ⚠️ Gemini-image {r.status_code}, жду 15с ({attempt}/2)...")
                time.sleep(15)
                continue
            if r.status_code == 404:
                return None
            if r.status_code != 200:
                print(f"    ⚠️ Gemini-image HTTP {r.status_code}")
                time.sleep(3)
                continue
            for cand in r.json().get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        img = Image.open(io.BytesIO(base64.b64decode(inline["data"]))).convert("RGB")
                        img.save("temp_post.jpg", format="JPEG", quality=92)
                        print(f"✅ Gemini-картинка ({os.path.getsize('temp_post.jpg')} байт)")
                        return "temp_post.jpg"
            time.sleep(3)
        except Exception as e:
            print(f"    ⚠️ Gemini-image: {e}")
            time.sleep(3)
    return None


def generate_image_cloudflare(prompt):
    url = (f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
           f"/ai/run/@cf/black-forest-labs/flux-1-schnell")
    sess = requests.Session()
    sess.headers.update({"Authorization": f"Bearer {CF_API_TOKEN}"})
    sess.proxies = {}
    for attempt in range(1, 3):
        print(f"[-] Cloudflare-картинка ({attempt}/2)...")
        try:
            r = sess.post(url, json={"prompt": _final_prompt(prompt)}, timeout=(10, 90))
            if r.status_code != 200:
                print(f"⚠️ Cloudflare HTTP {r.status_code}")
                time.sleep(2)
                continue
            ct = r.headers.get("Content-Type", "")
            img_bytes = None
            if "json" in ct:
                res = r.json().get("result", {})
                b64 = res.get("image") if isinstance(res, dict) else res
                if b64:
                    img_bytes = base64.b64decode(b64)
            elif "image" in ct:
                img_bytes = r.content
            if not img_bytes:
                time.sleep(2)
                continue
            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            img.save("temp_post.jpg", format="JPEG", quality=92)
            print(f"✅ Cloudflare-картинка ({os.path.getsize('temp_post.jpg')} байт)")
            return "temp_post.jpg"
        except Exception as e:
            print(f"⚠️ Cloudflare: {e}")
            time.sleep(3)
    return None


def make_image(prompt):
    if IMAGE_ENGINE == "gemini":
        img = generate_image_gemini(prompt)
        if img:
            return img
        print("    ⚠️ Gemini не смог, пробую Cloudflare...")
    return generate_image_cloudflare(prompt)


# =====================================================
# 5. ВКОНТАКТЕ
# =====================================================
def vk_request(method, token, **params):
    params.update({"access_token": token, "v": VK_API_VERSION})
    return requests.post(f"https://api.vk.com/method/{method}", data=params, timeout=60).json()


def vk_upload_photo(image_path, gid):
    last = None
    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
    for t in range(1, 4):
        try:
            up = vk_request("photos.getWallUploadServer", VK_TOKEN, group_id=gid)
            if "error" in up or not up.get("response", {}).get("upload_url"):
                raise RuntimeError(f"getWallUploadServer: {up.get('error') or up}")
            upload_url = up["response"]["upload_url"]
            sess = requests.Session()
            sess.trust_env = False
            sess.proxies = {}
            sess.headers.update({
                "User-Agent": ua, "Accept": "*/*",
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                "Origin": "https://vk.com", "Referer": "https://vk.com/",
            })
            with open(image_path, "rb") as f:
                r = sess.post(upload_url, files={"file1": ("upload.jpg", f, "image/jpeg")},
                              timeout=(15, 120))
            if r.status_code != 200:
                raise RuntimeError(f"upload HTTP {r.status_code}: {r.text[:200]!r}")
            try:
                ud = r.json()
            except Exception:
                raise RuntimeError(f"upload не JSON ({r.status_code}): {r.text[:200]!r}")
            if "error" in ud:
                raise RuntimeError(f"upload: {ud['error']}")
            if not ud.get("photo"):
                raise RuntimeError(f"пустой photo: {ud}")
            save = vk_request("photos.saveWallPhoto", VK_TOKEN, group_id=gid, **ud)
            if "error" in save or not save.get("response"):
                raise RuntimeError(f"saveWallPhoto: {save.get('error') or save}")
            ph = save["response"][0]
            if ph["owner_id"] > 0:
                print(f"    ⚠️ фото на личной стене (owner={ph['owner_id']})")
            return f"photo{ph['owner_id']}_{ph['id']}"
        except Exception as e:
            last = e
            print(f"    ⚠️ загрузка {t}/3: {e}")
            time.sleep(2 * t)
    raise RuntimeError(f"фото не загружено: {last}")


def post_to_vk(text, image_path=None):
    print("\n[-] ВК...")
    if not VK_GROUP_TOKEN or not VK_GROUP_ID:
        print("⚠️ пропуск ВК: нет VK_GROUP_TOKEN или VK_GROUP_ID")
        return False
    if not image_path or not os.path.exists(image_path):
        print("🚫 Нет фото — ВК НЕ публикуем")
        return False
    gid = str(VK_GROUP_ID).lstrip("-")
    owner_id = -int(gid)
    print("    [1/2] Загружаю фото...")
    try:
        att = vk_upload_photo(image_path, gid)
        print(f"    ✅ Фото: {att}")
    except Exception as e:
        print(f"    🚫 Фото не загружено: {e} — ВК НЕ публикуем")
        return False
    text = final_text(text)
    print("    [2/2] Публикую пост...")
    params = {"owner_id": owner_id, "message": text, "from_group": 1, "attachments": att}
    post = vk_request("wall.post", VK_GROUP_TOKEN, **params)
    if "error" in post:
        print(f"    ❌ wall.post: {post['error']}")
        return False
    print(f"    ✅ ВК опубликован. ID: {post['response']['post_id']}")
    return True


# =====================================================
# 6. ПРОГОН (картинка БЕЗ надписи)
# =====================================================
def run_once():
    try:
        headline, text, img_prompt = generate_post()
        if not text or not img_prompt:
            print("🚫 ИТОГ: поста НЕТ — генерация не дала текст/промпт")
            return False
        text = format_post(_clean(text))
        image_path = make_image(img_prompt)
        if not image_path:
            print("🚫 ИТОГ: поста НЕТ — картинка не получена")
            return False
        ok = post_to_vk(text, image_path)
        if image_path and os.path.exists(image_path):
            os.remove(image_path)
            print("🗑️ временный файл удалён")
        if ok:
            with open(".last_post", "w") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()) + " | " + (headline or ""))
            print("✅ ИТОГ: пост опубликован в ВК")
            return True
        print("🚫 ИТОГ: пост НЕ опубликован")
        return False
    except Exception as e:
        print(f"💥 ИТОГ: исключение: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    if os.getenv("RUN_ONCE") == "1":
        print("🚀 GitHub Actions: Эстетика момента (VK)")
        sys.exit(0 if run_once() else 1)
    else:
        print("🚀 локальный цикл: Эстетика момента (VK)")
        while True:
            run_once()
            time.sleep(14400)
