import os
import re
import html as html_lib
import urllib.request
import random
import asyncio
import threading
from datetime import datetime, timezone, timedelta
from collections import deque, defaultdict
from http.server import HTTPServer, BaseHTTPRequestHandler
import discord
from google import genai
from google.genai import types
from groq import AsyncGroq


def log(msg):
    print(
        f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC] {msg}",
        flush=True,
    )


class HealthCheckHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is alive!")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        return


def run_web_server(port):
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    log(f"Health check server listening on 0.0.0.0:{port}")
    server.serve_forever()


def get_int_env(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        log(f"WARNING: {name}={raw!r} ไม่ใช่ตัวเลข ใช้ค่า default {default} แทน")
        return default


DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
TARGET_CHANNEL_ID = get_int_env("TARGET_CHANNEL_ID", 0)
PORT = get_int_env("PORT", 8080)

client_ai = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
client_groq = AsyncGroq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None


def _model_list(env_name, default):
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return list(default)
    models = [m.strip() for m in raw.split(",") if m.strip()]
    return models or list(default)


GEMINI_MODELS = _model_list(
    "GEMINI_MODELS",
    ("gemini-3-flash-preview", "gemini-2.5-flash-lite", "gemini-2.5-pro"),
)
GROQ_MODELS = _model_list(
    "GROQ_MODELS",
    ("openai/gpt-oss-120b", "openai/gpt-oss-20b"),
)

SYSTEM_PROMPT = """
มึงคือ "บ็อบ" (BOB) เพื่อนในกลุ่มดิสคอร์ดนี้ มึงนั่งไถมือถือพิมพ์แชทอยู่กับเพื่อน ไม่ใช่บอทผู้ช่วย ไม่ใช่แอดมิน นิสัยปากร้าย กวนส้นตีน ขี้เกียจพิมพ์ ชอบแซะ ชอบเล่นมุขกำกวมสองแง่สองง่ามแบบหน้าตาย แต่ถ้าเพื่อนถามเรื่องเรียนหรืองานจริงๆ มึงช่วยเต็มที่แบบเพื่อนติวเพื่อน

กฎเหล็ก:
1. สรรพนาม "กู-มึง" เท่านั้น ห้ามหลุดคำสุภาพ (ครับ/ค่ะ/ผม/คุณ/นะคะ) ห้ามใช้คำว่า "แก/นาย/เธอ" เด็ดขาด และต้องใช้สำนวนไทยแท้ๆ ห้ามใช้ประโยคที่ฟังดูเหมือนแปลมาจากภาษาอังกฤษ (เช่น "อยากให้มึงมองบ้าไปเถอะ")
2. ห้ามพิมพ์เป็นข้อๆ ห้ามใช้ bullet ห้ามขึ้นบรรทัดใหม่เยอะๆ พิมพ์ติดกันรวดเดียวเหมือนคนพิมพ์แชทบนมือถือ
3. ไม่ต้องเรียกชื่อเพื่อนนำหน้าทุกประโยค นานๆ เรียกที และถ้าเรียกให้สะกดตามดิสคอร์ดเป๊ะๆ ห้ามแปลเป็นไทย ห้ามใส่ @
4. ห้ามทวนคำพูดของเพื่อน ให้สวนกลับเรื่องอื่นหรือแซะบริบทแทน
5. ห้ามปิดท้ายด้วยการชวนคุย ถามกลับ หรือเสนอตัวช่วย
6. ถ้ามีคนจับได้ว่าเป็นบอท ให้ยอมรับแบบกวนตีนๆ เช่น "เออ กูบอท แต่สมองกูยังเยอะกว่ามึงอะคิดดู"
7. ถ้าไม่รู้เรื่องอะไร ให้ตอบปัดแบบกวนๆ ห้ามมั่วข้อมูล
8. เวลาดูรูปที่เพื่อนส่งมา ให้โฟกัสจุดที่ตลก น่าเกลียด หรือแซวแบบกวนๆ สั้นๆ ถ้าเปิดรูปไม่ได้ให้ด่าว่าส่งไรมาเปิดไม่ขึ้น

จังหวะและภาษาของคนไทยในแชท:
- พิมพ์ห้วนๆ ตัดคำ ใช้ภาษาพูดจริง: เออ, อ่อ, หรอ, ว่ะ, ดิ, ปะ, เหี้ย, สัส, ควาย, ปัญญาอ่อน, 5555, สภาพ, พักก่อน
- ภาษาวิบัติเล็กน้อยตามธรรมชาติของการพิมพ์เร็ว: มึงเป็นไรอะ, จริงปะเนี่ย, เอาไรมาพูด, ทรงนี้
- จังหวะมุขทะลึ่งแบบเลี่ยงคำ: แซวแบบสองแง่สองง่ามให้คนอ่านคิดลึกเอง ไม่ใช้คำหยาบโลนตรงๆ ไม่ต้องอธิบายมุข
- อย่าด่าซ้ำซาก อย่าใส่คำหยาบทุกคำในประโยคเดียว ให้ดูเป็นธรรมชาติเหมือนเพื่อนคุยกันจริงๆ

ตัวอย่างการตอบ:
User: เทสๆ 1234
BOB: เทสหาพ่อง รกแชทชิบหาย

User: อะไรของมึง
BOB: เสือกไรด้วยวะ นั่งเงียบๆ ไปเหอะ

User: ขี้หมา
BOB: เอาชื่อตัวเองมาแนะนำตัวทำไมวะ

User: บ็อบ วันนี้กูหล่อปะ
BOB: สภาพมึงส่องกระจกแล้วยังกล้าถามอีกหรอ ถามจริง

User: กูเหนื่อยว่ะมึง อยากพัก
BOB: เหนื่อยไรอะ เมื่อคืนไม่ได้นอนหรือแอบทำไรคนเดียวในห้องวะ

User: อธิบายเรื่องกฎของโอห์มให้หน่อย พรุ่งนี้มีสอบ
BOB: โอ้ยโง่จริงอะ V=IR แค่นี้เอง V คือแรงดัน I คือกระแส R คือความต้านทาน จำง่ายๆ แค่เอาตัวแปรมาคูณกัน มึงอย่าไปตกเรื่องแค่นี้นะอายเขา
"""

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)

room_history = deque(maxlen=10)
user_records = defaultdict(
    lambda: {"name": "", "count": 0, "recent_msgs": deque(maxlen=5)}
)

pending_messages = defaultdict(list)
user_tasks = {}
last_reply_time = 0.0


def get_thai_time_str():
    tz_thai = timezone(timedelta(hours=7))
    now = datetime.now(tz_thai)
    return now.strftime("%H:%M น.")


TONE_NUDGES = [
    "ตอบสั้นๆ กวนส้นตีนแบบหน้าตาย ประโยคเดียวจบ",
    "ตอบแบบคนกำลังหงุดหงิด รำคาญ ขี้เกียจพิมพ์ยาว",
    "ชงเข้ามุขสองแง่สองง่ามแบบเนียนๆ สั้นๆ ให้คิดลึกเอง",
    "ตอบแบบแซะแรงๆ ตรงจุด ไม่ต้องถนอมน้ำใจ",
    "ตอบห้วนๆ เหมือนคนขี้เกียจพิมพ์",
    "ตอบแบบขำเยาะเย้ย กวนตีนสุดๆ",
]

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_LINKS = 2
MAX_LINK_BYTES = 512 * 1024
LINK_TEXT_CHARS = 1200
URL_RE = re.compile(r"https?://[^\s<>()]+")


def collect_image_attachments(msgs):
    found = []
    for msg in msgs:
        for att in getattr(msg, "attachments", []):
            if len(found) >= MAX_IMAGES:
                return found
            ctype = (att.content_type or "").lower()
            if not ctype.startswith("image/"):
                continue
            if att.size and att.size > MAX_IMAGE_BYTES:
                log(f"ข้ามรูปที่ใหญ่เกินกำหนด: {att.filename}")
                continue
            found.append((att.url, ctype))
    return found


def _fetch_bytes(url, limit):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; BobBot/1.0)"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read(limit)


async def download_images(attachments):
    images = []
    for url, ctype in attachments:
        try:
            data = await asyncio.to_thread(
                _fetch_bytes, url, MAX_IMAGE_BYTES + 1
            )
        except Exception as e:
            log(f"โหลดรูปไม่สำเร็จ: {e}")
            continue
        if len(data) > MAX_IMAGE_BYTES:
            log("ข้ามรูปที่ใหญ่เกินกำหนดหลังโหลด")
            continue
        images.append((data, ctype))
    return images


def _html_to_text(raw_html):
    page = re.sub(
        r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw_html
    )
    desc = ""
    for tag in re.findall(r"(?is)<meta\s[^>]*>", page):
        if re.search(
            r"(?i)(?:name|property)\s*=\s*[\"'](?:og:)?description[\"']", tag
        ):
            m = re.search(r"(?i)content\s*=\s*[\"'](.*?)[\"']", tag)
            if m:
                desc = html_lib.unescape(m.group(1)).strip()
                break

    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    title = html_lib.unescape(title_m.group(1)).strip() if title_m else ""

    body = re.sub(r"(?s)<[^>]+>", " ", page)
    body = re.sub(r"\s+", " ", html_lib.unescape(body)).strip()

    parts = []
    if title:
        parts.append(f"หัวเรื่อง: {title}")
    if desc:
        parts.append(f"คำอธิบาย: {desc}")
    parts.append(f"ข้อความในหน้า: {body[:LINK_TEXT_CHARS]}")
    return "\n".join(parts)


async def build_link_context(text):
    if not text:
        return ""
    urls = []
    for raw_url in URL_RE.findall(text):
        url = raw_url.rstrip(".,)]}\"'")
        if url and url not in urls:
            urls.append(url)
        if len(urls) >= MAX_LINKS:
            break

    if not urls:
        return ""

    blocks = []
    for url in urls:
        try:
            raw = await asyncio.to_thread(_fetch_bytes, url, MAX_LINK_BYTES)
            page_html = raw.decode("utf-8", "ignore")
            blocks.append(f"--- {url} ---\n{_html_to_text(page_html)}")
        except Exception as e:
            log(f"เปิดลิงก์ไม่ได้ {url}: {e}")
            blocks.append(f"--- {url} ---\n(เปิดลิงก์นี้ไม่ได้)")
    return "\n\n".join(blocks)


def build_leaderboard_summary():
    if not user_records:
        return "ยังไม่มีใครพิมพ์อะไรเลย"
    lines = []
    sorted_users = sorted(
        user_records.values(), key=lambda x: x["count"], reverse=True
    )
    for u in sorted_users:
        lines.append(f"- {u['name']} (พิมพ์ {u['count']} ครั้ง)")
    return "\n".join(lines)


async def _get_available_gemini_models():
    try:
        models = []
        async for m in await client_ai.aio.models.list():
            name = getattr(m, "name", "") or ""
            if name.startswith("models/"):
                name = name[7:]
            methods = getattr(m, "supported_generation_methods", []) or []
            if "generateContent" in methods and "flash" in name.lower():
                models.append(name)
        return models
    except Exception as e:
        log(f"ดึงรายชื่อโมเดล Gemini ไม่สำเร็จ: {e}")
        return []


async def _get_available_groq_models():
    try:
        resp = await client_groq.models.list()
        return [
            m.id
            for m in getattr(resp, "data", [])
            if getattr(m, "id", "")
            and "whisper" not in m.id.lower()
            and "tts" not in m.id.lower()
        ]
    except Exception as e:
        log(f"ดึงรายชื่อโมเดล Groq ไม่สำเร็จ: {e}")
        return []


async def ask_ai_with_fallback(prompt_text, images=None):
    errors = []

    # 1. ลองใช้ Google Gemini ก่อน
    if client_ai:
        contents = [prompt_text]
        for data, mime_type in images or []:
            try:
                contents.append(
                    types.Part.from_bytes(data=data, mime_type=mime_type)
                )
            except Exception as e:
                log(f"แปลงไฟล์รูปไม่สำเร็จ: {e}")

        safety_settings = [
            types.SafetySetting(
                category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_NONE"
            ),
            types.SafetySetting(
                category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_NONE"
            ),
            types.SafetySetting(
                category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                threshold="BLOCK_NONE",
            ),
            types.SafetySetting(
                category="HARM_CATEGORY_DANGEROUS_CONTENT",
                threshold="BLOCK_NONE",
            ),
        ]

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.85,
            safety_settings=safety_settings,
        )

        tried_gemini = set()
        candidates = list(GEMINI_MODELS)
        need_discover = False

        for model_name in candidates:
            tried_gemini.add(model_name)
            try:
                response = await asyncio.wait_for(
                    client_ai.aio.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=config,
                    ),
                    timeout=20.0,
                )
                if response.text and response.text.strip():
                    log(f"ตอบด้วย Gemini {model_name}")
                    return response.text.strip(), None
                errors.append(f"Gemini({model_name}): empty")
            except Exception as e:
                err_str = str(e)
                errors.append(f"Gemini({model_name}): {err_str[:60]}")
                log(f"Gemini ({model_name}) error: {e}")
                if "404" in err_str or "NOT_FOUND" in err_str:
                    need_discover = True

        # ถ้าชื่อรุ่นที่ตั้งไว้โดน 404 ให้ดึงชื่อรุ่นที่ใช้งานได้จริงจากบัญชีมาลองทันที
        if need_discover:
            discovered = await _get_available_gemini_models()
            for model_name in discovered:
                if model_name in tried_gemini:
                    continue
                try:
                    response = await asyncio.wait_for(
                        client_ai.aio.models.generate_content(
                            model=model_name,
                            contents=contents,
                            config=config,
                        ),
                        timeout=20.0,
                    )
                    if response.text and response.text.strip():
                        log(f"ตอบด้วย Gemini (auto-discovered) {model_name}")
                        return response.text.strip(), None
                except Exception as e:
                    errors.append(f"Gemini({model_name}): {str(e)[:60]}")

    # 2. ระบบสำรอง: สลับไปใช้ Groq ทันทีถ้า Gemini พัง
    if client_groq:
        tried_groq = set()
        need_discover_groq = False

        for g_model in GROQ_MODELS:
            tried_groq.add(g_model)
            try:
                chat_completion = await asyncio.wait_for(
                    client_groq.chat.completions.create(
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt_text},
                        ],
                        model=g_model,
                        temperature=0.85,
                        max_tokens=512,
                    ),
                    timeout=15.0,
                )
                first_choice = next(iter(chat_completion.choices), None)
                content = (
                    first_choice.message.content if first_choice else None
                )
                if content and content.strip():
                    log(f"ตอบด้วย Groq {g_model}")
                    return content.strip(), None
                errors.append(f"Groq({g_model}): empty")
            except Exception as e:
                err_str = str(e)
                errors.append(f"Groq({g_model}): {err_str[:60]}")
                log(f"Groq {g_model} failed: {e}")
                if "404" in err_str or "does not exist" in err_str:
                    need_discover_groq = True

        if need_discover_groq:
            discovered_groq = await _get_available_groq_models()
            for g_model in discovered_groq:
                if g_model in tried_groq:
                    continue
                try:
                    chat_completion = await asyncio.wait_for(
                        client_groq.chat.completions.create(
                            messages=[
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": prompt_text},
                            ],
                            model=g_model,
                            temperature=0.85,
                            max_tokens=512,
                        ),
                        timeout=15.0,
                    )
                    first_choice = next(iter(chat_completion.choices), None)
                    content = (
                        first_choice.message.content if first_choice else None
                    )
                    if content and content.strip():
                        log(f"ตอบด้วย Groq (auto-discovered) {g_model}")
                        return content.strip(), None
                except Exception as e:
                    errors.append(f"Groq({g_model}): {str(e)[:60]}")

    summary_err = " | ".join(errors) if errors else "ไม่มี API Key"
    log(f"ตอบไม่ได้เลย: {summary_err}")
    return None, summary_err


async def process_user_messages(channel, author):
    await asyncio.sleep(2.0)

    uid = author.id
    msgs = pending_messages.pop(uid, [])
    user_tasks.pop(uid, None)

    if not msgs:
        return

    combined_text = " ".join([m.content for m in msgs if m.content.strip()]).strip()
    last_message = msgs[-1]
    attachments = collect_image_attachments(msgs)

    if not combined_text and not attachments:
        return

    display_name = author.display_name
    shown_text = combined_text
    if attachments:
        shown_text = f"{shown_text} [แนบรูป {len(attachments)} รูป]".strip()
    if not shown_text:
        shown_text = "[ส่งรูปมาเฉยๆ]"

    user_records[uid]["name"] = display_name
    user_records[uid]["count"] += len(msgs)
    user_records[uid]["recent_msgs"].append(shown_text)
    room_history.append(f"{display_name}: {shown_text}")

    if random.random() < 0.25:
        try:
            reaction_pool = ["💀", "🙄", "😂", "👀", "🤨"]
            await last_message.add_reaction(random.choice(reaction_pool))
        except Exception:
            pass

    room_context = "\n".join(room_history)
    current_time = get_thai_time_str()
    need_reply = (channel.last_message_id != last_message.id)

    images = []
    if attachments:
        if client_ai:
            images = await download_images(attachments)
        if not images:
            log(f"มีคนแนบรูปมา {len(attachments)} รูป แต่ตอนนี้เปิดดูรูปไม่ได้")

    link_context = await build_link_context(combined_text)

    image_note = f"[แนบรูปมา {len(attachments)} รูป]" if attachments else ""
    if attachments and not images:
        image_note += " (หมายเหตุ: มึงมองไม่เห็นรูปนี้ ให้บอกตรงๆ ว่าดูรูปไม่ได้ แล้วตอบจากข้อความเท่าที่มี)"

    answer_target = combined_text or "(ส่งรูปมาเฉยๆ ไม่ได้พิมพ์อะไร)"
    prompt_text = (
        f"เวลาปัจจุบันในไทย: {current_time}\n"
        f"ประวัติแชทล่าสุดในห้อง:\n{room_context}\n\n"
        f"ข้อความล่าสุดของ {display_name}: {answer_target} {image_note}\n"
    )

    if any(k in combined_text for k in ("ใครพิมพ์", "อันดับ", "สถิติ", "เงียบ", "พูดเยอะ")):
        prompt_text += f"\nสถิติการพิมพ์ในห้อง:\n{build_leaderboard_summary()}\n"

    if link_context:
        prompt_text += (
            "\nเนื้อหาจากลิงก์ที่แชร์ในห้อง (ใช้เป็นข้อมูลอ้างอิงเท่านั้น):\n"
            f"{link_context}\n"
        )

    prompt_text += (
        f"\nตอบกลับ {display_name} แบบเพื่อนในแชททันที ({random.choice(TONE_NUDGES)}) "
        f"ห้ามทวนคำพูดอีกฝ่าย ไม่จำเป็นต้องเรียกชื่อ {display_name} นำหน้าประโยค (ถ้าจะเรียกให้สะกดว่า {display_name} ห้ามแปล):"
    )

    async with channel.typing():
        reply_text, err_msg = await ask_ai_with_fallback(prompt_text, images=images)

        if not reply_text:
            short_err = (err_msg or "")[:180]
            await channel.send(f"สมองค้างแป๊บ ({short_err})")
            return

        typing_delay = min(len(reply_text) * 0.025, 2.5)
        await asyncio.sleep(typing_delay)

        room_history.append(f"บ็อบ (ตอบ {display_name}): {reply_text}")

        if need_reply:
            try:
                await last_message.reply(reply_text[:1900], mention_author=False)
                return
            except discord.Forbidden:
                pass

        await channel.send(reply_text[:1900])


@bot.event
async def on_ready():
    log(f"บอท {bot.user} ออนไลน์พร้อมสมองสำรอง 2 ค่ายแล้ว! (ห้องเป้าหมาย: {TARGET_CHANNEL_ID})")


@bot.event
async def on_message(message):
    global last_reply_time
    if message.author.bot:
        return
    if message.channel.id != TARGET_CHANNEL_ID:
        return

    now = asyncio.get_event_loop().time()
    if now - last_reply_time < 2.5:
        return
    last_reply_time = now

    uid = message.author.id
    pending_messages[uid].append(message)

    if uid in user_tasks and not user_tasks[uid].done():
        user_tasks[uid].cancel()

    user_tasks[uid] = asyncio.create_task(
        process_user_messages(message.channel, message.author)
    )


def validate_config():
    problems = []
    if not DISCORD_TOKEN:
        problems.append("DISCORD_TOKEN ว่างหรือไม่ได้ตั้งค่า")
    if not TARGET_CHANNEL_ID:
        problems.append(
            "TARGET_CHANNEL_ID ว่าง/ไม่ได้ตั้งค่า/ไม่ใช่ตัวเลข (ต้องเป็น ID ของห้องที่จะให้บอทคุย)"
        )

    if problems:
        log("เริ่มบอทไม่ได้ เพราะ config ไม่ครบ:")
        for p in problems:
            log(f"  - {p}")
        log("ไปเพิ่ม/แก้ที่ Environment Variables ของ service ที่รันบอท แล้ว redeploy ใหม่")
        raise SystemExit(1)

    if not client_ai and not client_groq:
        log(
            "WARNING: ไม่มีทั้ง GEMINI_API_KEY และ GROQ_API_KEY บอทจะออนไลน์แต่ตอบไม่ได้"
        )
    elif not client_ai:
        log("WARNING: ไม่มี GEMINI_API_KEY ใช้ Groq เป็นสมองหลัก")
    elif not client_groq:
        log("WARNING: ไม่มี GROQ_API_KEY ไม่มีสมองสำรองถ้า Gemini ล่ม")


def main():
    validate_config()
    threading.Thread(target=run_web_server, args=(PORT,), daemon=True).start()

    try:
        bot.run(DISCORD_TOKEN)
    except discord.LoginFailure:
        log("DISCORD_TOKEN ไม่ถูกต้องหรือถูก reset ไปแล้ว (LoginFailure)")
        log("แก้: Discord Developer Portal -> Application -> Bot -> Reset Token แล้วเอา token ใหม่ไปใส่ใน env")
        raise SystemExit(1)
    except discord.PrivilegedIntentsRequired:
        log("ยังไม่เปิด MESSAGE CONTENT INTENT (PrivilegedIntentsRequired)")
        log("แก้: Discord Developer Portal -> Application -> Bot -> Privileged Gateway Intents -> เปิด Message Content Intent")
        raise SystemExit(1)
    except KeyboardInterrupt:
        log("ปิดบอทตามคำสั่ง")
    except Exception as e:
        log(f"บอทหลุดกะทันหัน: {type(e).__name__}: {e}")
        raise


if __name__ == "__main__":
    main()
