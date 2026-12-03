"""
3 kunlik A/B duel eksperimenti (Telegram bot).
Ishga tushirish:
  pip install "python-telegram-bot>=20"
  BOT_TOKEN=... ADMIN_ID=... python bot.py        (Windows: set BOT_TOKEN=... keyin python bot.py)
"""
import os, hashlib, sqlite3, random, time, datetime as dt
from dotenv import load_dotenv
load_dotenv()
from zoneinfo import ZoneInfo
from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

#  SOZLAMALAR 
TOKEN = os.environ["BOT_TOKEN"]            # @BotFather dan
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))  # o'zingning Telegram ID (/stats faqat senga ishlaydi)
START_DATE = dt.date.fromisoformat(os.environ.get("START_DATE", "2026-12-03"))  # 1-kun
TZ = ZoneInfo("Asia/Tashkent")
SALT = "o'zgartir-buni-biror-tasodifiy-gap-bilan"   # ID'lar hash qilinadi, xom ID saqlanmaydi

#  YO'NALISHLAR (qotirilgan matn, har duelda aynan shu)
DIR = {
    "K": "Sinf jamoasi bilan o'yin turniri",
    "M": "Sinfdoshlar haqida o'zimizning memlar",
    "R": "Sinfdagi odamlarning ochiq reytingi",
    "S": "Anonim e'tiroflar devori",
    "T": "“Sen qaysi tipsan?” shaxsiy testlar",
    "C": "7 kunlik musobaqa, g'olibga sovrin",
}
DAYS = {
    1: [("K","M"), ("R","C"), ("S","T"), ("K","R"), ("M","T")],
    2: [("S","C"), ("K","S"), ("M","C"), ("R","T"), ("K","T")],
    3: [("K","C"), ("M","R"), ("M","S"), ("R","S"), ("T","C")],
}

#  BAZA
db = sqlite3.connect("duel.db", check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS votes(uid TEXT, day INT, duel INT, pick TEXT, other TEXT, left TEXT, t REAL,
                                 PRIMARY KEY(uid, day, duel));
CREATE TABLE IF NOT EXISTS visits(uid TEXT, day INT, t REAL, PRIMARY KEY(uid, day));
""")

def uid_of(tg_id): return hashlib.sha256(f"{SALT}{tg_id}".encode()).hexdigest()[:16]
def today(): return (dt.datetime.now(TZ).date() - START_DATE).days + 1

def next_duel(uid, day):
    """Bugungi navbatdagi o'ynalmagan duel va tartib raqami."""
    done = {r[0] for r in db.execute("SELECT duel FROM votes WHERE uid=? AND day=?", (uid, day))}
    for i, pair in enumerate(DAYS[day]):
        if i not in done:
            return i, pair, len(done) + 1
    return None

def build(uid, day):
    """(matn, klaviatura) qaytaradi; klaviatura None bo'lsa — kun tugagan."""
    nd = next_duel(uid, day)
    if nd is None:
        return "Bugungisi tugadi ✅\nYangi duellar ertaga.", None
    i, pair, k = nd
    a, b = random.sample(pair, 2)  # chap/o'ng tasodifiy
    kb = M([[B(DIR[a], callback_data=f"v|{day}|{i}|{a}{b}|0")],
            [B(DIR[b], callback_data=f"v|{day}|{i}|{a}{b}|1")]])
    return f"{day}-kun · {k}/{len(DAYS[day])}\nQaysi biri qiziqroq?", kb

#  HANDLERLAR 
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    day = today()
    if day < 1:
        return await update.message.reply_text(f"Hali erta. Duellar {START_DATE} kuni boshlanadi.")
    if day > 3:
        return await update.message.reply_text("Duellar tugadi. Qatnashganing uchun rahmat.")
    u = uid_of(update.effective_user.id)
    db.execute("INSERT OR IGNORE INTO visits VALUES(?,?,?)", (u, day, time.time())); db.commit()
    text, kb = build(u, day)
    if kb is None:
        return await update.message.reply_text(text)
    await update.message.reply_text("10 soniya. Anonim. Qaysi biri yoqsa, shuni bos.")
    await update.message.reply_text(text, reply_markup=kb)

async def vote(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, d, i, ab, idx = q.data.split("|")
    d, i, idx = int(d), int(i), int(idx)
    if d != today():  # eski kun tugmasi
        return await q.edit_message_text("Bu duel eskirgan. /start ni bos.")
    u = uid_of(q.from_user.id)
    pick, other = ab[idx], ab[1 - idx]
    db.execute("INSERT OR IGNORE INTO votes VALUES(?,?,?,?,?,?,?)", (u, d, i, pick, other, ab[0], time.time()))
    db.execute("INSERT OR IGNORE INTO visits VALUES(?,?,?)", (u, d, time.time()))
    db.commit()
    text, kb = build(u, d)
    await q.edit_message_text(text, reply_markup=kb)

async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    day_users = {d: {r[0] for r in db.execute("SELECT uid FROM visits WHERE day=?", (d,))} for d in (1, 2, 3)}
    all_users = set().union(*day_users.values())
    d1 = day_users[1]
    back2, back3 = len(d1 & day_users[2]), len(d1 & day_users[3])
    retained = d1 & (day_users[2] | day_users[3])
    lines = ["ODAMLAR",
             f"Jami: {len(all_users)} | 1-kun: {len(d1)} | 2-kun: {len(day_users[2])} | 3-kun: {len(day_users[3])}",
             f"1-kun kirib qaytganlar: 2-kunga {back2}, 3-kunga {back3} ({len(d1)} dan)"]
    full = db.execute("SELECT COUNT(*) FROM (SELECT uid,day,COUNT(*) c FROM votes GROUP BY uid,day HAVING c>=5)").fetchone()[0]
    started = db.execute("SELECT COUNT(*) FROM (SELECT 1 FROM votes GROUP BY uid,day)").fetchone()[0]
    lines.append(f"Kunlik to'liq tugatish: {full}/{started}\n\nYO'NALISHLAR (g'alaba | odam>=2 | qaytgan odam)")
    rows = []
    for k in DIR:
        shown = db.execute("SELECT COUNT(*) FROM votes WHERE pick=? OR other=?", (k, k)).fetchone()[0]
        per = dict(db.execute("SELECT uid, COUNT(*) FROM votes WHERE pick=? GROUP BY uid", (k,)).fetchall())
        won = sum(per.values())
        ppl = [u for u, n in per.items() if n >= 2]
        rows.append((won / shown if shown else 0, k, won, shown, len(ppl), len([u for u in ppl if u in retained])))
    for rate, k, won, shown, ppl, ret in sorted(rows, reverse=True):
        lines.append(f"{k} {DIR[k]}\n   {won}/{shown} ({round(rate*100)}%) | {ppl} | {ret}")
    await update.message.reply_text("\n".join(lines))

async def myid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Sening ID: {update.effective_user.id}")

def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CallbackQueryHandler(vote, pattern=r"^v\|"))
    app.run_polling()

if __name__ == "__main__":
    main()