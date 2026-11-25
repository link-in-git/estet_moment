import requests
import time
import random
import os
import base64
import io
import json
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

# Художник — Gemini (nano banana). Cloudflare только аварийный запасной.
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
IMAGE_ENGINE = os.getenv("IMAGE_ENGINE", "gemini")

USED_TOPICS_FILE = os.getenv("USED_TOPICS_FILE", "used_topics.json")
MAX_USED_TOPICS = 1000

# ================= ПРОМПТ: ЭСТЕТИКА (масляная живопись) =================
PROMPT = """
Ты — автор атмосферных постов для канала об эстетике, ностальгии и настроении.

ШАГ 1: ПРИДУМАЙ ТЕМУ.
Хорошая тема — это конкретная, узнаваемая ситуация или место, которое вызывает эмоцию.
Плохая тема — абстракция ('красота', 'природа', 'город').
Примеры хороших тем: 'дождь за окном кафе в 9 вечера', 'пустая платформа метро в 6 утра',
'запах старых книг в бабушкиной библиотеке', 'неон, отражающийся в лужах после дождя'.
Тема должна быть ОДНОЙ конкретной сценой, не набором образов.

ШАГ 2: НАПИШИ ПОСТ.
1. ОЧЕНЬ КОРОТКИЙ текст (1-3 предложения, до 180 символов). Он должен вызывать ностальгию, уют или лёгкую меланхолию. Опиши ОДИН конкретный сенсорный détail: свет, звук, запах, текстуру. Без абстракций — только то, что можно почувствовать кожей.
2. В конце задай ПРОСТОЙ вопрос, на который легко ответить в комментариях (например: 'А у вас было такое?', 'Куда бы вы сбежали прямо сейчас?').
3. Придумай ЗАГОЛОВОК (до 30 символов) для наложения на картинку.
4. Напиши промпт для ИИ-художника на АНГЛИЙСКОМ. Это МАСЛЯНАЯ ЖИВОПИСЬ гуашью-импасто: "
   "thick impasto, palette knife, raised paint ridges, visible canvas texture, swirling brushwork. "
   "Палитра насыщенная комплементарная (violet+gold или cobalt+emerald). Настроение романтическое, символичное. "
   "Следуй выбранному 'визуальный стиль' из осей. НЕ photorealistic, НЕ 35mm, НЕ digital airbrush.

Формат ответа строго такой (без вступлений, без markdown):
ТЕМА: [твоя тема, 5-10 слов]
ЗАГОЛОВОК: [твой заголовок]
ТЕКСТ: [короткий атмосферный текст с вопросом в конце]
ПРОМПТ: [описание сцены на английском, oil painting]
"""

# ================= ОСИ РАЗНООБРАЗИЯ (живописные) =================
AX_TIME   = ["рассвет", "полдень", "золотой час", "сумерки", "глубокая ночь", "раннее утро"]
AX_SEASON = ["весна", "лето", "осень", "зима", "межсезонье"]
AX_PLACE  = ["мегаполис", "провинция", "интерьер", "побережье", "горы", "лес", "транспорт", "крыши"]
AX_MOOD   = ["уют", "меланхолия", "умиротворение", "одиночество", "предвкушение", "тихая тревога"]
AX_STYLE = [
    "импасто мастихин, завитки и вихри как у Ван Гога",
    "романтический символизм, импасто, фиолетово-золотая палитра",
    "классический масляный портрет, видимая текстура холста",
    "импасто, кобальт-изумрудная палитра, широкие мазки",
]
AX_SENSE  = ["свет", "звук", "запах", "текстура", "температура"]

# Единый живописный стиль + анти-артефакт негативы (для обоих движков)
PAINTERLY_SUFFIX = (
    ", thick impasto oil painting, palette knife strokes, raised paint ridges catching light, "
    "visible linen canvas texture, rich saturated complementary palette "
    "(violet-magenta-gold or cobalt-emerald), romantic symbolic dreamlike mood, "
    "classical fine-art museum quality, "
    "no photorealism, no smooth digital airbrush, no 3d render, no anime, "
    "no artifacts, no distortions, no deformed anatomy, no text, no letters, no watermark"
)


# =====================================================
# 1. ИСТОРИЯ ТЕМ
# =====================================================
def load_used_topics():
    if os.path.exists(USED_TOPICS_FILE):
        try:
            with open(USED_TOPICS_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            pass
    return set()


def save_used_topics(topics_set):
    topics_list = list(topics_set)[-MAX_USED_TOPICS:]
    try:
        with open(USED_TOPICS_FILE, "w", encoding="utf-8") as f:
            json.dump(topics_list, f, ensure_ascii=False)
    except Exception:
        pass


USED_TOPICS = load_used_topics()


def variety_block():
    recent = random.sample(sorted(USED_TOPICS), min(8, len(USED_TOPICS))) if USED_TOPICS else []
    return (
        "\n\nОБЯЗАТЕЛЬНЫЕ ОСИ ЭТОЙ СЦЕНЫ (используй именно их, чтобы посты не были однообразными):\n"
        f"время={random.choice(AX_TIME)}; сезон={random.choice(AX_SEASON)}; "
        f"место={random.choice(AX_PLACE)}; настроение={random.choice(AX_MOOD)}; "
        f"визуальный стиль={random.choice(AX_STYLE)}; сенсорный фокус={random.choice(AX_SENSE)}.\n"
        "АНТИ-КЛИШЕ: не делай очередной 'дождь за окном + кофе', 'неон в лужах', 'кот на подоконнике'. "
        "Если берёшь знакомый образ — поверни его необычно.\n"
        f"НЕ ПОВТОРЯЙ недавние темы и близкие варианты: {'; '.join(recent)}\n"
    )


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
    print(f"\n[{time.strftime('%H:%M:%S')}] ИИ генерирует пост (в базе {len(USED_TOPICS)} тем)")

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

            norm_theme = " ".join(theme.lower().split()).strip().rstrip(".,!?;:")
            if norm_theme in USED_TOPICS:
                print(f"    ⚠️ Попытка {attempt}: тема «{theme}» уже была, повторяю...")
                continue

            USED_TOPICS.add(norm_theme)
            save_used_topics(USED_TOPICS)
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
def generate_image_gemini(prompt):
    final_prompt = f"Thick impasto oil painting, palette knife, canvas texture. {prompt}{PAINTERLY_SUFFIX}"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_IMAGE_MODEL}:generateContent"
    sess = _gemini_session()

    for attempt in range(1, 5):  # 4 попытки, чтобы дождаться квоты Gemini
        try:
            r = sess.post(url, json={
                "contents": [{"parts": [{"text": final_prompt}]}],
            }, timeout=(15, 240))

            if r.status_code in (429, 503):
                print(f"    ⚠️ Gemini-image {r.status_code}, жду 30с (попытка {attempt}/4)...")
                time.sleep(30)
                continue
            if r.status_code == 404:
                print(f"    ⚠️ Модели {GEMINI_IMAGE_MODEL} нет для картинок")
                return None
            if r.status_code != 200:
                print(f"    ⚠️ Gemini-image HTTP {r.status_code}: {r.text[:200]}")
                time.sleep(3 * attempt)
                continue

            data = r.json()
            for cand in data.get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        img_bytes = base64.b64decode(inline["data"])
                        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                        img.save("temp_post.jpg", format="JPEG", quality=92,
                                 optimize=False, progressive=False)
                        print(f"✅ Gemini-картинка ({os.path.getsize('temp_post.jpg')} байт)")
                        return "temp_post.jpg"

            print("    ⚠️ В ответе Gemini нет картинки")
            time.sleep(3 * attempt)
        except Exception as e:
            print(f"    ⚠️ Ошибка Gemini-image: {e}")
            time.sleep(3 * attempt)
    return None


def generate_image_cloudflare(prompt):
    final_prompt = f"{prompt}{PAINTERLY_SUFFIX}"
    url = (f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
           f"/ai/run/@cf/black-forest-labs/flux-1-schnell")
    sess = requests.Session()
    sess.headers.update({"Authorization": f"Bearer {CF_API_TOKEN}"})
    sess.proxies = {}

    for attempt in range(1, 4):
        print(f"[-] Cloudflare-запасной (попытка {attempt}/3)...")
        try:
            r = sess.post(url, json={"prompt": final_prompt}, timeout=(10, 180))
            if r.status_code != 200:
                print(f"⚠️ Cloudflare HTTP {r.status_code}: {r.text[:150]}")
                time.sleep(2 * attempt)
                continue

            ct = r.headers.get("Content-Type", "")
            img_bytes = None
            if "json" in ct:
                data = r.json()
                result = data.get("result", {})
                img_b64 = result.get("image") if isinstance(result, dict) else result
                if img_b64:
                    img_bytes = base64.b64decode(img_b64)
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
    """Художник — Gemini. Cloudflare только если Gemini не смог (квота/сбой)."""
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
        line_height = 58
        padding = 28
        box_height = len(lines) * line_height + padding * 2

        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.rectangle([(0, h - box_height), (w, h)], fill=(0, 0, 0, 170))
        img = Image.alpha_composite(img, overlay)

        draw_text = ImageDraw.Draw(img)
        y = h - box_height + padding
        for line in lines:
            bbox = draw_text.textbbox((0, 0), line, font=font)
            x = (w - (bbox[2] - bbox[0])) / 2
            draw_text.text((x, y), line, font=font, fill="white")
            y += line_height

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
    r = requests.post(f"https://api.vk.com/method/{method}", data=params, timeout=60)
    return r.json()


def vk_upload_photo(image_path, gid):
    last_err = None
    for try_num in range(1, 4):
        try:
            up = vk_request("photos.getWallUploadServer", VK_TOKEN, group_id=gid)
            if "error" in up:
                raise RuntimeError(f"getWallUploadServer: {up['error']}")
            upload_url = up["response"]["upload_url"]

            sess = requests.Session()
            sess.proxies = {}
            with open(image_path, "rb") as f:
                r = sess.post(upload_url, files={"file1": ("upload.jpg", f, "image/jpeg")}, timeout=120)

            try:
                up_data = r.json()
            except Exception:
                snippet = (r.text[:300] if r.text else "<пустое тело>")
                raise RuntimeError(f"upload вернул НЕ JSON (status={r.status_code}): {snippet!r}")

            if "error" in up_data:
                raise RuntimeError(f"upload: {up_data['error']}")
            if not up_data.get("photo"):
                raise RuntimeError(f"upload вернул пустой photo: {up_data}")

            save = vk_request("photos.saveWallPhoto", VK_TOKEN, group_id=gid, **up_data)
            if "error" in save:
                raise RuntimeError(f"saveWallPhoto: {save['error']}")

            photo = save["response"][0]
            if photo["owner_id"] > 0:
                print(f"    ⚠️ фото на ЛИЧНОЙ стене (owner={photo['owner_id']}). "
                      f"Добавьте владельца user-токена в руководители сообщества!")
            print(f"    [debug] upload ok на попытке {try_num}")
            return f"photo{photo['owner_id']}_{photo['id']}"

        except Exception as e:
            last_err = e
            print(f"    ⚠️ Попытка загрузки {try_num}/3: {e}")
            time.sleep(2 * try_num)

    raise RuntimeError(f"Не удалось загрузить фото за 3 попытки. Последняя ошибка: {last_err}")


def post_to_vk(text, image_path=None):
    print("\n[-] Публикуем в ВКонтакте...")
    if not VK_GROUP_TOKEN or not VK_GROUP_ID:
        print("⚠️ Пропускаю ВК.")
        return

    gid = str(VK_GROUP_ID).lstrip("-")
    owner_id = -int(gid)

    attachments = None
    if image_path and os.path.exists(image_path):
        print("    [1/2] Загружаю фото...")
        try:
            attachments = vk_upload_photo(image_path, gid)
            print(f"    ✅ Фото загружено: {attachments}")
        except Exception as e:
            print(f"    ⚠️ Не удалось загрузить фото: {e}")

    print("    [2/2] Публикую пост...")
    params = {"owner_id": owner_id, "message": text, "from_group": 1}
    if attachments:
        params["attachments"] = attachments

    post = vk_request("wall.post", VK_GROUP_TOKEN, **params)
    if "error" in post:
        print(f"    ❌ wall.post: {post['error']}")
    else:
        print(f"    ✅ ВК опубликован. ID: {post['response']['post_id']}")


# =====================================================
# 7. TELEGRAM (с retry на 429)
# =====================================================
def post_to_telegram(text, image_path=None):
    if not TG_TOKEN or not TG_CHANNEL:
        return
    print("\n[-] Публикуем в Telegram...")

    max_attempts = 5
    for attempt in range(1, max_attempts + 1):
        try:
            if image_path and os.path.exists(image_path):
                with open(image_path, "rb") as photo:
                    files = {'photo': ('image.jpg', photo, 'image/jpeg')}
                    r = requests.post(
                        f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
                        data={"chat_id": TG_CHANNEL, "caption": text[:1024]},
                        files=files, timeout=60
                    )
            else:
                r = requests.post(
                    f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                    json={"chat_id": TG_CHANNEL, "text": text[:1024]},
                    timeout=60
                )

            if r.status_code == 429:
                retry_after = r.json().get("parameters", {}).get("retry_after", 30)
                wait = retry_after + 10 + (attempt * 5)
                print(f"    ⚠️ Telegram 429: жду {wait}с (попытка {attempt}/{max_attempts})...")
                time.sleep(wait)
                continue

            if r.status_code == 200:
                print("✅ Telegram: опубликовано")
                return True
            if r.status_code == 403:
                print(f"❌ ТГ 403: бот не админ канала. {r.text[:200]}")
                return False
            if r.status_code == 400:
                print(f"❌ ТГ 400: неверный chat_id/caption. {r.text[:200]}")
                return False

            print(f"❌ ТГ HTTP {r.status_code}: {r.text[:200]}")
            return False

        except Exception as e:
            print(f"⚠️ Ошибка ТГ (попытка {attempt}): {e}")
            time.sleep(10 * attempt)

    print(f"❌ Telegram: не удалось после {max_attempts} попыток")
    return False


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
