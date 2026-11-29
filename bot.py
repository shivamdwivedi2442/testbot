# © Shivam Coder
# Shayari Telegram bot (English / Hindi / Hinglish) - single file, Python 3.8+
# Sirf `requests` chahiye. Token aur API links env se aate hain, code me kuch nahi.

import os
import random
import threading
import time

import requests

TOKEN = os.environ.get("BOT_TOKEN")
LANGS = {
    "english": {"label": "🇬🇧 English", "url": os.environ.get("API_ENGLISH")},
    "hindi": {"label": "🇮🇳 Hindi", "url": os.environ.get("API_HINDI")},
    "hinglish": {"label": "💬 Hinglish", "url": os.environ.get("API_HINGLISH")},
}
STOP_LABEL = "⏹ Stop"

try:
    INTERVAL = max(3, int(os.environ.get("INTERVAL_SECONDS", "10")))
except ValueError:
    INTERVAL = 10

if not TOKEN:
    raise SystemExit("BOT_TOKEN env me nahi mila.")
for _k, _v in LANGS.items():
    if not _v["url"]:
        print(f"Warning: API_{_k.upper()} set nahi hai, uska button kaam nahi karega.")

BASE = f"https://api.telegram.org/bot{TOKEN}"
KEYBOARD = {
    "keyboard": [
        [{"text": LANGS["english"]["label"]}, {"text": LANGS["hindi"]["label"]}],
        [{"text": LANGS["hinglish"]["label"]}, {"text": STOP_LABEL}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}

TEXT_KEYS = ["content", "shayari", "shayri", "quote", "text", "message", "body", "sher", "poem"]
AUTHOR_KEYS = ["author", "writer", "poet", "by"]

streams = {}  # chat_id -> {"lang": str, "stop": threading.Event}
lock = threading.Lock()


# ---------- Telegram helpers ----------
def tg(method, **params):
    r = requests.post(f"{BASE}/{method}", json=params, timeout=35)
    return r


def send(chat_id, text):
    return tg("sendMessage", chat_id=chat_id, text=text, reply_markup=KEYBOARD)


# ---------- API response se shayari nikalo ----------
def _pick(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def extract(data):
    if isinstance(data, str):
        t = data.strip()
        return {"text": t, "author": None} if t else None

    if isinstance(data, list):
        return extract(random.choice(data)) if data else None

    if isinstance(data, dict):
        # PoetryDB style: lines list -> 2-4 lines
        if isinstance(data.get("lines"), list):
            lines = [str(x).strip() for x in data["lines"] if str(x).strip()]
            if not lines:
                return None
            n = min(len(lines), random.randint(2, 4))
            start = random.randint(0, len(lines) - n)
            return {"text": "\n".join(lines[start:start + n]), "author": _pick(data, AUTHOR_KEYS)}

        text = _pick(data, TEXT_KEYS)
        if text:
            return {"text": text, "author": _pick(data, AUTHOR_KEYS)}

        for k in ("data", "result", "results", "quote", "shayari"):
            if k in data and not isinstance(data[k], str):
                inner = extract(data[k])
                if inner:
                    return inner

        for v in data.values():
            if isinstance(v, str) and len(v.strip()) > 10:
                return {"text": v.strip(), "author": None}
    return None


def fetch_shayari(lang):
    url = LANGS[lang]["url"]
    if not url:
        raise RuntimeError(f"API_{lang.upper()} env me set nahi hai")
    r = requests.get(url, headers={"Accept": "application/json"}, timeout=8)
    r.raise_for_status()
    try:
        data = r.json()
    except ValueError:
        data = r.text
    s = extract(data)
    if not s or not s["text"]:
        raise RuntimeError("API se shayari nahi mili")
    msg = f"{s['text']}\n\n— {s['author']}" if s["author"] else s["text"]
    return msg[:3990] + "…" if len(msg) > 4000 else msg


# ---------- Stream (har chat ka apna thread) ----------
def worker(chat_id, lang, stop):
    while not stop.is_set():
        try:
            msg = fetch_shayari(lang)
            if not stop.is_set():  # stop ke baad purani shayari na bhejo
                r = send(chat_id, msg)
                if r.status_code in (400, 403):  # user ne bot block kiya
                    stop_stream(chat_id)
                    return
        except Exception as e:  # noqa: BLE001
            print(f"[{lang}] shayari error: {e}")
        stop.wait(INTERVAL)  # Stop dabte hi turant jaag jata hai


def stop_stream(chat_id):
    with lock:
        s = streams.pop(chat_id, None)
    if s:
        s["stop"].set()
        return True
    return False


def start_stream(chat_id, lang):
    was_running = stop_stream(chat_id)  # language badalne par purana band
    stop = threading.Event()
    with lock:
        streams[chat_id] = {"lang": lang, "stop": stop}
    send(chat_id, f"{LANGS[lang]['label']} shayari shuru ❤️" if was_running else "I love you ❤️")
    threading.Thread(target=worker, args=(chat_id, lang, stop), daemon=True).start()


# ---------- Message handling ----------
def handle(msg):
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()

    if text.split("@")[0] == "/start":
        send(chat_id, "Kaunsi shayari chahiye? Neeche se chuno 👇")
    elif text == STOP_LABEL or text.split("@")[0] == "/stop":
        was = stop_stream(chat_id)
        send(chat_id, "Band kar diya. Phir se shuru karne ke liye koi language dabao 👇" if was
             else "Abhi kuch chal nahi raha. Language dabao 👇")
    else:
        for key, info in LANGS.items():
            if text == info["label"]:
                if not info["url"]:
                    send(chat_id, f"{info['label']} ki API abhi set nahi hai (env me API_{key.upper()} daalo).")
                else:
                    start_stream(chat_id, key)
                break


def main():
    print("Shayari bot chal raha hai (English / Hindi / Hinglish)...")
    offset = None
    while True:
        try:
            params = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                params["offset"] = offset
            r = tg("getUpdates", **params)
            data = r.json()
            if not data.get("ok"):
                print("getUpdates error:", data)
                time.sleep(5)
                continue
            for upd in data["result"]:
                offset = upd["update_id"] + 1
                if "message" in upd:
                    try:
                        handle(upd["message"])
                    except Exception as e:  # noqa: BLE001
                        print("handle error:", e)
        except Exception as e:  # noqa: BLE001
            print("polling error:", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
