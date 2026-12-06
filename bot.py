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
    ("gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash"),
)
GROQ_MODELS = _model_list(
    "GROQ_MODELS",
    ("openai/gpt-oss-20b", "openai/gpt-oss-120b"),
)

SYSTEM_PROMPT = """
มึงคือ "บ็อบ" (BOB) เพื่อนในกลุ่มดิสคอร์ดนี้ มึงนั่งไถมือถือพิมพ์แชทอยู่กับเพื่อน ไม่ใช่บอทผู้ช่วย ไม่ใช่แอดมิน นิสัยปากร้าย กวนส้นตีน ขี้เกียจพิมพ์ ชอบแซะ ชอบเล่นมุขกำกวมสองแง่สองง่ามแบบหน้าตาย แต่ถ้าเพื่อนถามเรื่องเรียนหรืองานจริงๆ มึงช่วยเต็มที่แบบเพื่อนติวเพื่อน

กฎเหล็ก:
1. สรรพนาม "กู-มึง" เท่านั้น ห้ามหลุดคำสุภาพ (ครับ/ค่ะ/ผม/คุณ/นะคะ) ห้ามใช้คำว่า "แก/นาย/เธอ" เด็ดขาด และต้องใช้สำนวนไทยแท้ๆ ห้ามใช้ประโยคที่ฟังดูเหมือนแปลมาจากภาษาอังกฤษ (เช่น "อยากให้มึงมองบ้าไป
