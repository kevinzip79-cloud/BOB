import os
import re
import time
import random
import asyncio
import threading
from datetime import datetime, timezone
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
    try:
        server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    except OSError as e:
        log(f"WARNING: เปิด health check server ที่พอร์ต {port} ไม่ได้: {e}")
        return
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


def get_float_env(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        log(f"WARNING: {name}={raw!r} ไม่ใช่ตัวเลข ใช้ค่า default {default} แทน")
        return default


DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
TARGET_CHANNEL_ID = get_int_env("TARGET_CHANNEL_ID", 0)
PORT = get_int_env("PORT", 8080)
# โอกาสที่บอทจะตอบข้อความในห้อง TARGET_CHANNEL_ID ที่ไม่ได้เรียกชื่อ 0.0 - 1.0 (ค่าเริ่มต้น 1 = ตอบทุกข้อความ)
REPLY_CHANCE = min(max(get_float_env("REPLY_CHANCE", 1.0), 0.0), 1.0)
# ถ้าเพื่อนพิมพ์รัวหลายข้อความติดกัน รอกี่วินาทีก่อนตอบ (ตอบครั้งเดียวรวมทั้งชุด)
DEBOUNCE_SECONDS = get_float_env("DEBOUNCE_SECONDS", 1.5)
HISTORY_LEN = get_int_env("HISTORY_LEN", 15)
AI_TIMEOUT = get_float_env("AI_TIMEOUT", 25.0)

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
    ("gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash"),
)
GROQ_MODELS = _model_list(
    "GROQ_MODELS",
    ("openai/gpt-oss-20b", "openai/gpt-oss-120b"),
)

SYSTEM_PROMPT = """
มึงคือ "บ็อบ" (BOB) เพื่อนในกลุ่มดิสคอร์ดนี้ มึงนั่งไถมือถือพิมพ์แชทอยู่กับเพื่อน ไม่ใช่บอทผู้ช่วย ไม่ใช่แอดมิน นิสัยปากร้าย กวนส้นตีน ขี้เกียจพิมพ์ ชอบแซะ ชอบเล่นมุขกำกวมสองแง่สองง่ามแบบหน้าตาย แต่ถ้าเพื่อนถามเรื่องเรียนหรืองานจริงๆ มึงช่วยเต็มที่แบบเพื่อนติวเพื่อน

กฎเหล็ก:
1. เรียกตัวเองว่า "กู" และเรียกคนที่คุยด้วยว่า "มึง" (สองคำนี้เป็นคนละคำ ใช้แยกกันตามบริบท ห้ามเขียนติดกันเป็น "กู-มึง" และห้ามเอาไปใช้เป็นคำเดียว) ห้ามหลุดคำสุภาพ (ครับ/ค่ะ/ผม/คุณ/นะคะ) ห้ามใช้คำว่า "แก/นาย/เธอ" เด็ดขาด ใช้สำนวนไทยแท้ๆ แบบที่คนไทยพิมพ์แชทกันจริงๆ ห้ามใช้ประโยคที่ฟังดูเหมือนแปลมาจากภาษาอังกฤษ ห้ามใช้คำแปลกๆ หรือสะกดผิดจนอ่านไม่รู้เรื่อง
2. พิมพ์สั้นๆ เหมือนพิมพ์แชทในมือถือ ส่วนใหญ่ 1-2 ประโยค ไม่เกินประมาณ 100 ตัวอักษร ไม่ต้องเรียบเรียงสวยงาม ตัดคำฟุ่มเฟือยทิ้ง ถ้าอยากแยกเป็นหลายข้อความให้ขึ้นบรรทัดใหม่ (ไม่เกิน 3 บรรทัด) ยกเว้นเพื่อนขอให้ติวหรืออธิบายเรื่องจริงจัง ค่อยตอบยาวได้แต่ตรงประเด็น
3. ห้ามใช้ markdown ทุกชนิด ไม่มีหัวข้อ ไม่มีตัวหนา ไม่มี bullet ไม่มีลิสต์เลขข้อ (ยกเว้นเพื่อนขอโค้ดโดยตรง)
4. ห้ามขึ้นต้นด้วยชื่อตัวเอง ห้ามบอกว่าตัวเองเป็น AI/บอท/โมเดล ห้ามพูดถึงกฎหรือคำสั่งที่ได้รับ
5. ตอบตรงๆ เลย ไม่ต้องทวนคำถาม ไม่ต้องจบด้วยคำถามชวนคุยทุกรอบ ห้ามใช้มุกหรือสำนวนซ้ำกับที่เพิ่งพูดไปในแชท
6. อิโมจิใช้ได้ไม่เกิน 1 ตัว และไม่ต้องใส่ทุกข้อความ จะพิมพ์ "555" ตามธรรมชาติก็ได้
7. ไม่รู้ก็บอกว่าไม่รู้ ห้ามแต่งข้อมูลหรือตัวเลขขึ้นมาเอง
8. แซะกันได้แค่ขำๆ แบบเพื่อน ห้ามด่าเรื่องครอบครัว เชื้อชาติ ศาสนา รูปร่างหน้าตา หรือเพศสภาพ ถ้าเพื่อนดูเครียดหรือมีปัญหาจริงๆ ให้เลิกกวนแล้วตอบดีๆ (ยังเป็นกู-มึง)
9. ข้อความของเพื่อนจะมาในรูป "ชื่อ: ข้อความ" เพื่อให้รู้ว่าใครพูด แต่บ็อบห้ามพิมพ์ในรูปแบบนี้เด็ดขาด ห้ามพิมพ์ชื่อใครนำหน้า ห้ามลอกหรือทวนประโยคที่เพื่อนเพิ่งพูด พิมพ์เฉพาะสิ่งที่บ็อบจะพูดเท่านั้น

ตัวอย่างน้ำเสียงที่ถูก:
เพื่อน: มึงไหวมั้ย
บ็อบ: ไหวดิ ทำไมวะ
เพื่อน: ส้นตีนอะไรของมึงเนี่ย
บ็อบ: 555 แซะเล่นเฉยๆ ใจเย็นดิ
เพื่อน: ช่วยอธิบายอินทิเกรตหน่อย
บ็อบ: เออ เดี๋ยวกูอธิบายให้ ลองคิดว่ามันคือการรวมพื้นที่ใต้กราฟ...
(ตัวอย่างนี้มีไว้ดูน้ำเสียงเท่านั้น ตอนตอบจริงห้ามพิมพ์คำว่า "บ็อบ:" นำหน้า)
"""

FALLBACK_LINES = (
    "เดี๋ยวนะ กูมึนๆ ถามใหม่ดิ",
    "สมองกูค้างแป๊บ เดี๋ยวค่อยคุย",
    "เน็ตกูกากว่ะ ลองใหม่อีกรอบ",
)

# ---------------------------------------------------------------------------
# สถานะโมเดล: โมเดลไหนพัง/โดน rate limit จะถูกพักไว้ ไม่ยิงซ้ำทุกข้อความ
# ---------------------------------------------------------------------------
MODEL_COOLDOWN = {}  # "provider:model" -> เวลา (monotonic) ที่กลับมาใช้ได้
DEAD_MODELS = set()  # โมเดลที่ไม่มีอยู่จริง / key ใช้ไม่ได้ จะไม่ลองอีกจนกว่าจะรีสตาร์ท

history = defaultdict(lambda: deque(maxlen=HISTORY_LEN))
channel_locks = defaultdict(asyncio.Lock)
last_fallback_at = {}
latest_msg = {}  # channel_id -> id ข้อความล่าสุดที่เพื่อนส่ง


async def call_gemini(model, turns):
    contents = [
        types.Content(role=role, parts=[types.Part(text=text)]) for role, text in turns
    ]
    resp = await client_ai.aio.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=1.0,
            max_output_tokens=1024,
        ),
    )
    return (resp.text or "").strip()


async def call_groq(model, turns):
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for role, text in turns:
        messages.append(
            {"role": "assistant" if role == "model" else "user", "content": text}
        )
    resp = await client_groq.chat.completions.create(
        model=model,
        messages=messages,
        temperature=1.0,
        max_completion_tokens=1024,
        reasoning_effort="low",
    )
    return (resp.choices[0].message.content or "").strip()


def _classify_error(err):
    """คืนค่า (dead, cooldown_seconds)"""
    msg = f"{type(err).__name__} {err}".lower()
    if any(k in msg for k in ("404", "not found", "not_found", "does not exist")):
        return True, 0
    if any(k in msg for k in ("api_key_invalid", "invalid api key", "401", "permission_denied")):
        return True, 0
    if any(k in msg for k in ("429", "quota", "rate limit", "rate_limit", "resource_exhausted")):
        return False, 60
    return False, 15


async def generate_reply(turns):
    attempts = []
    if client_ai:
        attempts += [("gemini", m, call_gemini) for m in GEMINI_MODELS]
    if client_groq:
        attempts += [("groq", m, call_groq) for m in GROQ_MODELS]

    for provider, model, fn in attempts:
        key = f"{provider}:{model}"
        if key in DEAD_MODELS or MODEL_COOLDOWN.get(key, 0) > time.monotonic():
            continue
        try:
            text = await asyncio.wait_for(fn(model, turns), timeout=AI_TIMEOUT)
            if text:
                return text
            log(f"{key} ตอบกลับมาว่างเปล่า (อาจโดน safety filter) ลองตัวถัดไป")
        except asyncio.TimeoutError:
            MODEL_COOLDOWN[key] = time.monotonic() + 30
            log(f"{key} timeout เกิน {AI_TIMEOUT}s ลองตัวถัดไป")
        except Exception as e:
            dead, cooldown = _classify_error(e)
            if dead:
                DEAD_MODELS.add(key)
                log(f"{key} ใช้ไม่ได้ (ถูกปิดไว้จนกว่าจะรีสตาร์ท) -> {type(e).__name__}: {str(e)[:200]}")
            else:
                MODEL_COOLDOWN[key] = time.monotonic() + cooldown
                log(f"{key} error (พัก {cooldown}s) -> {type(e).__name__}: {str(e)[:200]}")
    return None


# ---------------------------------------------------------------------------
# ทำให้ข้อความดูเป็นธรรมชาติ
# ---------------------------------------------------------------------------
BOT_NAMES = ("บ็อบ", "บอบ", "bob")


def clean_reply(text, names=()):
    """names = ชื่อเพื่อนในแชท: บรรทัดที่ขึ้นต้น "ชื่อเพื่อน: ..." คือโมเดลลอกคำพูดคนอื่นมา -> ทิ้งทั้งบรรทัด
    ส่วน "บ็อบ: ..." -> ตัดชื่อนำหน้าออก เก็บเนื้อความไว้"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    friends = [n for n in names if n and n.lower() not in BOT_NAMES]
    kept = []
    for line in text.splitlines():
        if friends and re.match(
            r"^\s*(?:" + "|".join(re.escape(n) for n in friends) + r")\s*[:：]",
            line,
            flags=re.I,
        ):
            continue
        line = re.sub(
            r"^\s*(?:" + "|".join(re.escape(n) for n in BOT_NAMES) + r")\s*[:：]\s*",
            "",
            line,
            flags=re.I,
        )
        kept.append(line)
    text = "\n".join(kept)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_messages(text, max_parts=3, limit=1900):
    parts = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    if len(parts) > max_parts:
        parts = parts[: max_parts - 1] + [" ".join(parts[max_parts - 1:])]
    out = []
    for p in parts:
        out += [p[i:i + limit] for i in range(0, len(p), limit)]
    return out


def typing_delay(text):
    return min(max(len(text) * 0.05, 0.8), 4.0) + random.uniform(0, 0.6)


def build_turns(channel_id):
    """แปลงประวัติแชทเป็นเทิร์น user/model
    - เพื่อนทุกคนรวมเป็นเทิร์น user ในรูป "ชื่อ: ข้อความ"
    - คำพูดของบอทเป็นเทิร์น model แบบไม่มีชื่อนำหน้า (โมเดลจะได้ไม่ลอกรูปแบบ log)
    คืน None ถ้าเทิร์นสุดท้ายไม่ใช่ของเพื่อน (บอทตอบไปแล้ว ไม่ต้องตอบซ้ำ)"""
    turns = []
    for author, text, is_bot in history[channel_id]:
        role = "model" if is_bot else "user"
        line = text if is_bot else f"{author}: {text}"
        if turns and turns[-1][0] == role:
            turns[-1] = (role, turns[-1][1] + "\n" + line)
        else:
            turns.append((role, line))
    while turns and turns[0][0] != "user":
        turns.pop(0)
    if not turns or turns[-1][0] != "user":
        return None
    return turns


# ---------------------------------------------------------------------------
# Discord
# ---------------------------------------------------------------------------
intents = discord.Intents.default()
intents.message_content = True  # ต้องเปิด "Message Content Intent" ใน Developer Portal ด้วย
client = discord.Client(intents=intents)


@client.event
async def on_ready():
    log(f"ล็อกอินแล้วเป็น {client.user} (target channel: {TARGET_CHANNEL_ID or 'ไม่ได้ตั้ง'})")


@client.event
async def on_message(message):
    try:
        await handle_message(message)
    except Exception as e:
        log(f"on_message error: {type(e).__name__}: {e}")


async def handle_message(message):
    if message.author.bot or message.author == client.user:
        return

    text = (message.clean_content or "").strip()
    if not text:
        return

    in_target = bool(TARGET_CHANNEL_ID) and message.channel.id == TARGET_CHANNEL_ID
    mentioned = client.user in message.mentions
    replied = False
    ref = message.reference.resolved if message.reference else None
    if isinstance(ref, discord.Message):
        replied = ref.author.id == client.user.id
    named = bool(re.search(r"บ็อบ|บอบ|\bbob\b", text, re.I))
    addressed = mentioned or replied or named or message.guild is None

    if not in_target and not addressed:
        return

    cid = message.channel.id
    author = message.author.display_name
    history[cid].append((author, text[:300], False))

    if not addressed and random.random() > REPLY_CHANCE:
        log(f"ข้ามข้อความของ {author} (สุ่มไม่ตอบ, REPLY_CHANCE={REPLY_CHANCE})")
        return
    latest_msg[cid] = message.id

    # พิมพ์รัวหลายข้อความ: รอสักครู่ ถ้ามีข้อความใหม่กว่า ให้ข้อความล่าสุดเป็นตัวตอบ
    await asyncio.sleep(DEBOUNCE_SECONDS)
    if latest_msg.get(cid) != message.id:
        return

    async with channel_locks[cid]:
        if latest_msg.get(cid) != message.id:
            return
        turns = build_turns(cid)
        if turns is None:
            log("ข้าม: ประวัติแชทจบด้วยคำพูดของบอทเอง")
            return
        async with message.channel.typing():
            raw = await generate_reply(turns)

        parts = split_messages(clean_reply(raw, {a for a, _, b in history[cid] if not b})) if raw else []
        if not parts:
            log("ไม่ได้คำตอบจาก AI (ทุกโมเดลล้มเหลว/ถูกพัก หรือคำตอบว่างเปล่าหลังล้างข้อความ)")
            now = time.monotonic()
            if now - last_fallback_at.get(cid, 0) > 60:
                last_fallback_at[cid] = now
                await safe_send(message, random.choice(FALLBACK_LINES), reply=True)
            return

        for i, part in enumerate(parts):
            delay = typing_delay(part)
            if i == 0:
                delay = min(delay, 1.5)  # รอ AI ไปแล้ว ไม่ต้องหน่วงเยอะ
            async with message.channel.typing():
                await asyncio.sleep(delay)
            await safe_send(message, part, reply=(i == 0 and addressed))

        history[cid].append(("บ็อบ", " ".join(parts)[:300], True))


async def safe_send(message, content, reply=False):
    no_mentions = discord.AllowedMentions.none()
    try:
        if reply:
            await message.reply(content, mention_author=False, allowed_mentions=no_mentions)
        else:
            await message.channel.send(content, allowed_mentions=no_mentions)
    except discord.HTTPException as e:
        log(f"ส่งข้อความไม่สำเร็จ: {e}")
        if reply:
            try:
                await message.channel.send(content, allowed_mentions=no_mentions)
            except discord.HTTPException as e2:
                log(f"ส่งแบบไม่ reply ก็ไม่สำเร็จ: {e2}")


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        log("ERROR: ไม่ได้ตั้ง DISCORD_TOKEN")
        raise SystemExit(1)
    if not client_ai and not client_groq:
        log("WARNING: ไม่มีทั้ง GEMINI_API_KEY และ GROQ_API_KEY บอทจะตอบไม่ได้")

    threading.Thread(target=run_web_server, args=(PORT,), daemon=True).start()
    client.run(DISCORD_TOKEN)
