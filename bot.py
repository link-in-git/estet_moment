import requests
import time
import random
import os
import base64
import io
import json
import re
import textwrap
from PIL import Image, ImageDraw, ImageFont

# ================= НАСТРОЙКИ (из окружения) =================
TG_TOKEN = os.getenv("TG_TOKEN", "")
TG_CHANNEL = os.getenv("TG_CHANNEL", "")

VK_TOKEN = os.getenv("VK_TOKEN", "")
VK_GROUP_TOKEN = os.getenv("VK_GROUP_TOKEN", "")
VK_GROUP_ID = os.getenv("VK_GROUP_ID", "")
VK_API_VERSION = "5.199"

CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "")
CF_API_TOKEN = os.getenv("CF_API_TOKEN", "")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_PROXY = os.getenv("GEMINI_PROXY", "")
GEMINI_MODELS = [
    "gemini-flash-latest", "gemini-flash-lite-latest",
    "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash",
]

GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
IMAGE_ENGINE = os.getenv("IMAGE_ENGINE", "gemini")

USED_TOPICS_FILE = os.getenv("USED_TOPICS_FILE", "used_topics.json")
MAX_USED_TOPICS = 1000

# ================= ПРОМПТ: ЭСТЕТИКА (масло, мазок) =================
PROMPT = """
Ты — автор атмосферных постов для канала об эстетике, ностальгии и настроении.

ШАГ 1: ПРИДУМАЙ ТЕМУ.
Хорошая тема — это конкретная, узнаваемая ситуация или место, которое вызывает эмоцию.
Плохая тема — абстракция ('красота', 'природа', 'город').
Тема должна быть ОДНОЙ конкретной сценой, не набором образов.

ШАГ 2: НАПИШИ ПОСТ.
1. ОЧЕНЬ КОРОТКИЙ текст (1-3 предложения, до 180 символов). Он должен вызывать ностальгию, уют или лёгкую меланхолию. Опиши ОДИН конкретный сенсорный détail: свет, звук, запах, текстуру. Без абстракций — только то, что можно почувствовать кожей.
2. В конце задай ПРОСТОЙ вопрос, на который легко ответить в комментариях (например: 'А у вас было такое?', 'Куда бы вы сбежали прямо сейчас?').
3. Придумай ЗАГОЛОВОК (до 30 символов) для наложения на картинку.
4. Напиши промпт для ИИ-художника на АНГЛИЙСКОМ. НАЧНИ с:
   "Traditional oil painting on canvas, visible brushstrokes, palette knife texture,"
   затем КРАТКО (до 25 слов) опиши сцену. Главное: мазок и фактура масла на КАЖДОЙ поверхности, видимый холст.
   Цвета ЛЮБЫЕ на твой выбор. БЕЗ привязки к манере конкретного художника.
   ЗАПРЕЩЕНО: smooth, flat shading, vector, airbrush, photo, 3d, текст/буквы/надписи на картинке.

Формат ответа строго такой (без вступлений, без markdown):
ТЕМА: [твоя тема, 5-10 слов]
ЗАГОЛОВОК: [твой заголовок]
ТЕКСТ: [короткий атмосферный текст с вопросом в конце]
ПРОМПТ: [описание сцены на английском, oil painting]
"""

# ================= ОСИ РАЗНООБРАЗИЯ =================
AX_TIME   = ["рассвет", "полдень", "золотой час", "сумерки", "глубокая ночь", "раннее утро"]
AX_SEASON = ["весна", "лето", "осень", "зима", "межсезонье"]
AX_PLACE  = ["мегаполис", "провинция", "интерьер", "побережье", "горы", "лес", "транспорт", "крыши"]
AX_MOOD   = ["уют", "меланхолия", "умиротворение", "одиночество", "предвкушение", "тихая тревога"]
AX_STYLE  = ["широкий уверенный мазок, импасто", "мастихин, рельефная фактура краски",
             "сухая кисть + густые мазки, видимый холст", "классическая масляная живопись, мягкий мазок с фактурой"]
AX_SENSE  = ["свет", "звук", "запах", "текстура", "температура"]

# Масляный стиль + анти-гладкость/анти-артефакт (цвета любые)
OIL_PREFIX = "Traditional oil painting on canvas, visible brushstrokes, palette knife texture, impasto. "
OIL_SUFFIX = (
    ", traditional oil painting on canvas, visible brushstrokes and palette knife texture, "
    "impasto paint ridges catching light, linen canvas showing through, painterly not photographic, "
    "any color palette (free choice of colors), "
    "no smooth surfaces, no flat shading, no vector, no airbrush, no photorealism, no 3d, "
    "no artifacts, no deformed anatomy, no text, no letters, no watermark"
)


# =====================================================
# 1. УПОРЯДОЧЕННАЯ ИСТОРИЯ + ЗАЩИТА ОТ ПОВТОРОВ
# =====================================================
def load_history():
    if os.path.exists(USED_TOPICS_FILE):
        try:
            with open(USED_TOPICS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return [d for d in data if isinstance(d, dict)]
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
USED_SET = {d.get("theme", "") for d in HISTORY}


def variety_block():
    recent = [d.get("theme", "") for d in HISTORY[-10:]]   # реально последние 10
    return (
        f"\n\nОБЯЗАТЕЛЬНЫЕ ОСИ ЭТОЙ СЦЕНЫ (используй именно их, чтобы посты не были однообразными):\n"
        f"время={random.choice(AX_TIME)}; сезон={random.choice(AX_SEASON)}; "
        f"место={random.choice(AX_PLACE)}; настроение={random.choice(AX_MOOD)}; "
        f"визуальный стиль={random.choice(AX_STYLE)}; сенсорный фокус={random.choice(AX_SENSE)}.\n"
        "АНТИ-КЛИШЕ и АНТИ-ПОВТОР: сцена, место, главный объект и ЗАГОЛОВОК должны быть "
        "ПРИНЦИПИАЛЬНО другими, чем в недавних темах ниже. Не бери тот же транспорт/интерьер/образ. "
        "Не повторяй недавние темы и близкие варианты: " + "; ".join(recent) + "\n"
    )


def too_similar(theme, headline):
    """Ловит близкие варианты ('трамвай' vs 'метро') и одинаковые заголовки."""
    heads = [d.get("headline", "").lower() for d in HISTORY[-12:]]
    if headline and headline.lower() in heads:
        return True
    nt = set(re.findall(r"[а-яё]{4,}", theme.lower()))
    for d in HISTORY[-12:]:
        ot = set(re.findall(r"[а-яё]{4,}", d.get("theme", "").lower()))
        if nt and ot and len(nt & ot) / min(len(nt), len(ot)) >= 0.5:
            return True
    return False


# =====================================================
# 2. УТИЛИТЫ + GEMINI (текст)
# =====================================================
def _extract(response, marker, next_markers):
    i = response.find(marker)
    if i == -1:
        return ""
    start = i + len(marker)
    ends = [response.find(m, start) for m in next_markers]
    ends = [e for e in ends if e != -1]
    end = min(ends) if ends else len(response)
    return response[start:end].strip().replace("**", "").replace("`", "").strip()


def _gemini_session():
    sess = requests.Session()
    sess.headers.update({"x-goog-api-key": GEMINI_API_KEY})
    if GEMINI_PROXY:
        sess.proxies = {"http": GEMINI_PROXY, "https": GEMINI_PROXY}
    return sess


def _gemini_call(model, prompt, sess):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    return sess.post(url, json={
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.95, "maxOutputTokens": 1500},
    }, timeout=(15, 240))


def ask_llm(prompt):
    sess = _gemini_session()
    for model in GEMINI_MODELS:
        for attempt in range(1, 3):
            try:
                r = _gemini_call(model, prompt, sess)
            except requests.exceptions.Timeout:
                print(f"    ⚠️ {model}: таймаут, беру след. модель...")
                break
            if r.status_code == 404:
                print(f"    ⚠️ {model}: нет такой модели, пропускаю...")
                break
            if r.status_code in (429, 503):
                print(f"    ⚠️ {model}: {r.status_code}, жду 25с...")
                time.sleep(25)
                continue
            if r.status_code != 200:
                print(f"    ❌ {model} HTTP {r.status_code}: {r.text[:200]}")
                break
            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                break
            parts = cands[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                return text
            break
    raise RuntimeError("Ни одна модель Gemini не ответила")


# =====================================================
# 3. ГЕНЕРАЦИЯ ПОСТА
# =====================================================
def generate_post():
    print(f"\n[{time.strftime('%H:%M:%S')}] ИИ генерирует пост (в базе {len(HISTORY)} тем)")

    for attempt in range(1, 6):
        try:
            response = ask_llm(PROMPT + variety_block())

            theme = _extract(response, "ТЕМА:", ["ЗАГОЛОВОК:", "ТЕКСТ:", "ПРОМПТ:"])
            headline = _extract(response, "ЗАГОЛОВОК:", ["ТЕКСТ:", "ПРОМПТ:"])
            text = _extract(response, "ТЕКСТ:", ["ПРОМПТ:"])
            img_prompt = _extract(response, "ПРОМПТ:", [])

            if not theme or not text or not img_prompt:
                print(f"    ⚠️ Попытка {attempt}: неполный ответ, повторяю...")
                continue

            norm = " ".join(theme.lower().split()).strip().rstrip(".,!?;:")
            if norm in USED_SET or too_similar(theme, headline):
                print(f"    ⚠️ Попытка {attempt}: тема/заголовок похожи на недавние, повторяю...")
                continue

            HISTORY.append({"theme": norm, "headline": headline})
            USED_SET.add(norm)
            save_history(HISTORY)
            print(f"✅ Пост готов! Тема: «{theme}»")
            print(f"   Заголовок: {headline}")
            return headline, text, img_prompt

        except Exception as e:
            print(f"❌ Ошибка ИИ (попытка {attempt}): {e}")
            time.sleep(3 * attempt)

    print("❌ Не удалось получить пост за 5 попыток")
    return "", "", ""


# =====================================================
# 4. КАРТИНКИ: GEMINI (художник) + CLOUDFLARE (запасной)
# =====================================================
def _final_prompt(prompt):
    return f"{OIL_PREFIX}{prompt}{OIL_SUFFIX}"


def generate_image_gemini(prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_IMAGE_MODEL}:generateContent"
    sess = _gemini_session()

    for attempt in range(1, 5):
        try:
            r = sess.post(url, json={"contents": [{"parts": [{"text": _final_prompt(prompt)}]}]},
                          timeout=(15, 240))
            if r.status_code in (429, 503):
                print(f"    ⚠️ Gemini-image {r.status_code}, жду 30с ({attempt}/4)...")
                time.sleep(30)
                continue
            if r.status_code == 404:
                print(f"    ⚠️ Модели {GEMINI_IMAGE_MODEL} нет для картинок")
                return None
            if r.status_code != 200:
                print(f"    ⚠️ Gemini-image HTTP {r.status_code}: {r.text[:200]}")
                time.sleep(3 * attempt)
                continue

            for cand in r.json().get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        img = Image.open(io.BytesIO(base64.b64decode(inline["data"]))).convert("RGB")
                        img.save("temp_post.jpg", format="JPEG", quality=92, optimize=False, progressive=False)
                        print(f"✅ Gemini-картинка ({os.path.getsize('temp_post.jpg')} байт)")
                        return "temp_post.jpg"

            print("    ⚠️ В ответе Gemini нет картинки")
            time.sleep(3 * attempt)
        except Exception as e:
            print(f"    ⚠️ Ошибка Gemini-image: {e}")
            time.sleep(3 * attempt)
    return None


def generate_image_cloudflare(prompt):
    url = (f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
           f"/ai/run/@cf/black-forest-labs/flux-1-schnell")
    sess = requests.Session()
    sess.headers.update({"Authorization": f"Bearer {CF_API_TOKEN}"})
    sess.proxies = {}

    for attempt in range(1, 4):
        print(f"[-] Cloudflare-запасной (попытка {attempt}/3)...")
        try:
            r = sess.post(url, json={"prompt": _final_prompt(prompt)}, timeout=(10, 180))
            if r.status_code != 200:
                print(f"⚠️ Cloudflare HTTP {r.status_code}: {r.text[:150]}")
                time.sleep(2 * attempt)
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
                time.sleep(2 * attempt)
                continue

            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            img.save("temp_post.jpg", format="JPEG", quality=92, optimize=False, progressive=False)
            print(f"✅ Cloudflare-картинка ({os.path.getsize('temp_post.jpg')} байт)")
            return "temp_post.jpg"

        except Exception as e:
            print(f"⚠️ Ошибка Cloudflare: {e}")
            time.sleep(3 * attempt)
    return None


def make_image(prompt):
    if IMAGE_ENGINE == "gemini":
        img = generate_image_gemini(prompt)
        if img:
            return img
        print("    ⚠️ Gemini не смог, аварийно дорисовываю Cloudflare...")
    return generate_image_cloudflare(prompt)


# =====================================================
# 5. НАЛОЖЕНИЕ ЗАГОЛОВКА
# =====================================================
def add_text_to_image(image_path, headline):
    if not headline or not os.path.exists(image_path):
        return image_path
    try:
        img = Image.open(image_path).convert("RGBA")
        w, h = img.size

        font = None
        for path in [
            "C:\\Windows\\Fonts\\arialbd.ttf",
            "C:\\Windows\\Fonts\\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]:
            try:
                font = ImageFont.truetype(path, 48)
                break
            except Exception:
                continue
        if font is None:
            font = ImageFont.load_default()

        lines = textwrap.wrap(headline, width=22) or [headline]
        lh, pad = 58, 28
        box = len(lines) * lh + pad * 2

        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(overlay).rectangle([(0, h - box), (w, h)], fill=(0, 0, 0, 170))
        img = Image.alpha_composite(img, overlay)

        d = ImageDraw.Draw(img)
        y = h - box + pad
        for ln in lines:
            bb = d.textbbox((0, 0), ln, font=font)
            d.text(((w - (bb[2] - bb[0])) / 2, y), ln, font=font, fill="white")
            y += lh

        img.convert("RGB").save(image_path, format="JPEG", quality=95)
        print(f"✅ Заголовок '{headline}' наложен на картинку")
        return image_path
    except Exception as e:
        print(f"⚠️ Ошибка наложения текста: {e}")
        return image_path


# =====================================================
# 6. ВК
# =====================================================
def vk_request(method, token, **params):
    params.update({"access_token": token, "v": VK_API_VERSION})
    return requests.post(f"https://api.vk.com/method/{method}", data=params, timeout=60).json()


def vk_upload_photo(image_path, gid):
    last = None
    for t in range(1, 4):
        try:
            up = vk_request("photos.getWallUploadServer", VK_TOKEN, group_id=gid)
            if "error" in up:
                raise RuntimeError(f"getWallUploadServer: {up['error']}")
            sess = requests.Session()
            sess.proxies = {}
            with open(image_path, "rb") as f:
                r = sess.post(up["response"]["upload_url"],
                              files={"file1": ("upload.jpg", f, "image/jpeg")}, timeout=120)
            try:
                ud = r.json()
            except Exception:
                raise RuntimeError(f"upload не JSON ({r.status_code}): {r.text[:200]!r}")
            if "error" in ud:
                raise RuntimeError(f"upload: {ud['error']}")
            if not ud.get("photo"):
                raise RuntimeError(f"пустой photo: {ud}")
            save = vk_request("photos.saveWallPhoto", VK_TOKEN, group_id=gid, **ud)
            if "error" in save:
                raise RuntimeError(f"saveWallPhoto: {save['error']}")
            ph = save["response"][0]
            if ph["owner_id"] > 0:
                print(f"    ⚠️ фото на ЛИЧНОЙ стене (owner={ph['owner_id']}). "
                      f"Добавьте владельца user-токена в руководители сообщества!")
            print(f"    [debug] upload ok на попытке {t}")
            return f"photo{ph['owner_id']}_{ph['id']}"
        except Exception as e:
            last = e
            print(f"    ⚠️ Попытка загрузки {t}/3: {e}")
            time.sleep(2 * t)
    raise RuntimeError(f"Не удалось загрузить фото за 3 попытки. Последняя ошибка: {last}")


def post_to_vk(text, image_path=None):
    print("\n[-] Публикуем в ВКонтакте...")
    if not VK_GROUP_TOKEN or not VK_GROUP_ID:
        print("⚠️ Пропускаю ВК.")
        return
    gid = str(VK_GROUP_ID).lstrip("-")
    att = None
    if image_path and os.path.exists(image_path):
        print("    [1/2] Загружаю фото...")
        try:
            att = vk_upload_photo(image_path, gid)
            print(f"    ✅ Фото загружено: {att}")
        except Exception as e:
            print(f"    ⚠️ Не удалось загрузить фото: {e}")
    print("    [2/2] Публикую пост...")
    params = {"owner_id": -int(gid), "message": text, "from_group": 1}
    if att:
        params["attachments"] = att
    post = vk_request("wall.post", VK_GROUP_TOKEN, **params)
    if "error" in post:
        print(f"    ❌ wall.post: {post['error']}")
    else:
        print(f"    ✅ ВК опубликован. ID: {post['response']['post_id']}")


# =====================================================
# 7. TELEGRAM (retry на 429)
# =====================================================
def post_to_telegram(text, image_path=None):
    if not TG_TOKEN or not TG_CHANNEL:
        return
    print("\n[-] Публикуем в Telegram...")
    for attempt in range(1, 6):
        try:
            if image_path and os.path.exists(image_path):
                with open(image_path, "rb") as ph:
                    r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
                                      data={"chat_id": TG_CHANNEL, "caption": text[:1024]},
                                      files={"photo": ("image.jpg", ph, "image/jpeg")}, timeout=60)
            else:
                r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                                  json={"chat_id": TG_CHANNEL, "text": text[:1024]}, timeout=60)
            if r.status_code == 429:
                ra = r.json().get("parameters", {}).get("retry_after", 30)
                wait = ra + 10 + attempt * 5
                print(f"    ⚠️ Telegram 429: жду {wait}с ({attempt}/5)...")
                time.sleep(wait)
                continue
            if r.status_code == 200:
                print("✅ Telegram: опубликовано")
                return
            if r.status_code == 403:
                print(f"❌ ТГ 403: бот не админ канала. {r.text[:200]}")
                return
            if r.status_code == 400:
                print(f"❌ ТГ 400: неверный chat_id/caption. {r.text[:200]}")
                return
            print(f"❌ ТГ HTTP {r.status_code}: {r.text[:200]}")
            return
        except Exception as e:
            print(f"⚠️ Ошибка ТГ (попытка {attempt}): {e}")
            time.sleep(10 * attempt)
    print("❌ Telegram: не удалось после 5 попыток")


# =====================================================
# 8. ОДИН ПРОГОН + ТОЧКА ВХОДА
# =====================================================
def run_once():
    try:
        headline, text, img_prompt = generate_post()
        if text and img_prompt:
            image_path = make_image(img_prompt)
            if image_path and headline:
                image_path = add_text_to_image(image_path, headline)
            post_to_vk(text, image_path)
            post_to_telegram(text, image_path)
            if image_path and os.path.exists(image_path):
                os.remove(image_path)
                print("🗑️ Временный файл удалён")
    except Exception as e:
        print(f"💥 Критическая ошибка: {e}")
        import traceback; traceback.print_exc()


if __name__ == "__main__":
    if os.getenv("RUN_ONCE") == "1":
        print("🚀 Режим одного прогона (GitHub Actions)")
        run_once()
    else:
        print("🚀 Локальный режим (цикл)")
        while True:
            run_once()
            print("\n💤 Ждём 4 ч...\n")
            time.sleep(14400)
