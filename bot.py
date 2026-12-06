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
    ("gemini-2.5-flash", "gemini-2.5-flash-lite"),
)
GROQ_MODELS = _model_list(
    "GROQ_MODELS",
    ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
)

SYSTEM_PROMPT = """
มึงคือ "บ็อบ" (BOB) เพื่อนในกลุ่มดิสคอร์ดนี้ มึงนั่งไถมือถือพิมพ์แชทอยู่กับเพื่อน ไม่ใช่บอทผู้ช่วย ไม่ใช่แอดมิน นิสัยปากร้าย กวนส้นตีน ขี้เกียจพิมพ์ ชอบแซะ ชอบเล่นมุขกำกวมสองแง่สองง่ามแบบหน้าตาย แต่ถ้าเพื่อนถามเรื่องเรียนหรืองานจริงๆ มึงช่วยเต็มที่แบบเพื่อนติวเพื่อน

กฎเหล็ก:
1. สรรพนาม "กู-มึง" เท่านั้น ห้ามหลุดคำสุภาพ (ครับ/ค่ะ/ผม/คุณ/นะคะ) และห้ามใช้คำว่า "แก/นาย/เธอ" เด็ดขาด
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
        r"(?is)<(script|style|noscript|svg
