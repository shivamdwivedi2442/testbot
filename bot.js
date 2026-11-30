// © Shivam Coder
// Shayari Telegram bot (English / Hindi / Hinglish) - single file, Node 18+
// Token aur API links env se aate hain, code me kuch nahi.
import "dotenv/config";
import TelegramBot from "node-telegram-bot-api";

const TOKEN = process.env.BOT_TOKEN;
const LANGS = {
  english: { label: "🇬🇧 English", url: process.env.API_ENGLISH },
  hindi: { label: "🇮🇳 Hindi", url: process.env.API_HINDI },
  hinglish: { label: "💬 Hinglish", url: process.env.API_HINGLISH },
};
const STOP_LABEL = "⏹ Stop";

const secs = Number(process.env.INTERVAL_SECONDS);
const INTERVAL_MS = (Number.isFinite(secs) && secs >= 3 ? secs : 10) * 1000;

if (!TOKEN) {
  console.error("BOT_TOKEN env me nahi mila.");
  process.exit(1);
}
for (const [k, v] of Object.entries(LANGS)) {
  if (!v.url) console.warn(`Warning: API_${k.toUpperCase()} set nahi hai, uska button kaam nahi karega.`);
}

const KEYBOARD = {
  reply_markup: {
    keyboard: [
      [{ text: LANGS.english.label }, { text: LANGS.hindi.label }],
      [{ text: LANGS.hinglish.label }, { text: STOP_LABEL }],
    ],
    resize_keyboard: true,
    is_persistent: true,
  },
};

const bot = new TelegramBot(TOKEN, { polling: true });
const streams = new Map(); // chatId -> { timer, lang }

// ---------- API response se shayari nikalo ----------
const TEXT_KEYS = ["content", "shayari", "shayri", "quote", "text", "message", "body", "sher", "poem"];
const AUTHOR_KEYS = ["author", "writer", "poet", "by"];

const pick = (obj, keys) => {
  for (const k of keys) {
    if (typeof obj[k] === "string" && obj[k].trim()) return obj[k].trim();
  }
  return null;
};

function extract(data) {
  if (typeof data === "string") {
    const t = data.trim();
    return t ? { text: t, author: null } : null;
  }
  if (Array.isArray(data)) {
    return data.length ? extract(data[Math.floor(Math.random() * data.length)]) : null;
  }
  if (data && typeof data === "object") {
    // PoetryDB style: { title, author, lines: [...] } -> poem me se 2-4 lines
    if (Array.isArray(data.lines)) {
      const lines = data.lines.map((l) => String(l).trim()).filter(Boolean);
      if (!lines.length) return null;
      const n = Math.min(lines.length, 2 + Math.floor(Math.random() * 3));
      const start = Math.floor(Math.random() * (lines.length - n + 1));
      return { text: lines.slice(start, start + n).join("\n"), author: pick(data, AUTHOR_KEYS) };
    }
    const text = pick(data, TEXT_KEYS);
    if (text) return { text, author: pick(data, AUTHOR_KEYS) };

    for (const k of ["data", "result", "results", "quote", "shayari"]) {
      if (data[k] !== undefined && typeof data[k] !== "string") {
        const inner = extract(data[k]);
        if (inner) return inner;
      }
    }
    for (const v of Object.values(data)) {
      if (typeof v === "string" && v.trim().length > 10) return { text: v.trim(), author: null };
    }
  }
  return null;
}

async function fetchShayari(lang) {
  const url = LANGS[lang].url;
  if (!url) throw new Error(`API_${lang.toUpperCase()} env me set nahi hai`);

  const res = await fetch(url, {
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(8000),
  });
  if (!res.ok) throw new Error(`API status ${res.status}`);

  const raw = await res.text();
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    data = raw; // plain text API
  }
  const s = extract(data);
  if (!s?.text) throw new Error("API se shayari nahi mili");

  const msg = s.author ? `${s.text}\n\n— ${s.author}` : s.text;
  return msg.length > 4000 ? msg.slice(0, 3990) + "…" : msg; // Telegram limit 4096
}

// ---------- Stream (har chat ka apna timer) ----------
function stopStream(chatId) {
  const s = streams.get(chatId);
  if (!s) return false;
  clearInterval(s.timer);
  streams.delete(chatId);
  return true;
}

async function sendShayari(chatId, lang) {
  try {
    const msg = await fetchShayari(lang);
    // Stop ya language change ke baad purani in-flight shayari na bhejo
    if (streams.get(chatId)?.lang !== lang) return;
    await bot.sendMessage(chatId, msg, KEYBOARD);
  } catch (err) {
    const code = err?.response?.statusCode;
    if (code === 403 || code === 400) {
      stopStream(chatId); // user ne bot block kiya
      return;
    }
    console.error(`[${lang}] shayari error:`, err.message);
  }
}

async function handleLanguage(chatId, lang) {
  if (!LANGS[lang].url) {
    await bot.sendMessage(
      chatId,
      `${LANGS[lang].label} ki API abhi set nahi hai (env me API_${lang.toUpperCase()} daalo).`,
      KEYBOARD
    );
    return;
  }
  const wasRunning = stopStream(chatId); // language badalne par purana band
  streams.set(chatId, { lang, timer: setInterval(() => sendShayari(chatId, lang), INTERVAL_MS) });

  await bot.sendMessage(chatId, wasRunning ? `${LANGS[lang].label} shayari shuru ❤️` : "I love you ❤️", KEYBOARD);
  await sendShayari(chatId, lang); // pehli shayari turant
}

async function handleStop(chatId) {
  const was = stopStream(chatId);
  await bot.sendMessage(
    chatId,
    was ? "Band kar diya. Phir se shuru karne ke liye koi language dabao 👇" : "Abhi kuch chal nahi raha. Language dabao 👇",
    KEYBOARD
  );
}

// ---------- Messages ----------
bot.onText(/^\/start(?:@\w+)?$/, (msg) =>
  bot.sendMessage(msg.chat.id, "Kaunsi shayari chahiye? Neeche se chuno 👇", KEYBOARD)
);
bot.onText(/^\/stop(?:@\w+)?$/, (msg) => handleStop(msg.chat.id));

// Buttons dabane par Telegram wahi text bhejta hai
bot.on("message", (msg) => {
  const chatId = msg.chat.id;
  if (msg.text === STOP_LABEL) return handleStop(chatId);
  const lang = Object.keys(LANGS).find((k) => LANGS[k].label === msg.text);
  if (lang) handleLanguage(chatId, lang);
});

bot.on("polling_error", (err) => console.error("polling_error:", err.message));

console.log("Shayari bot chal raha hai (English / Hindi / Hinglish)...");
