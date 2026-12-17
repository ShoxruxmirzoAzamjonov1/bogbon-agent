"""Bog'bon Ustoz agenti: Telegram kanalga postlarni vaqtida chiqaradi
va navbat kamaysa Claude yordamida yangi postlar tayyorlaydi."""
import html, json, os, re, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests

TZ = ZoneInfo("Asia/Tashkent")
ROOT = os.path.dirname(os.path.abspath(__file__))
POSTS_FILE = os.path.join(ROOT, "posts.json")
TOPICS_FILE = os.path.join(ROOT, "topics.json")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL = os.getenv("TELEGRAM_CHANNEL_ID", "")      # vergul bilan: kanal,guruh (kanal birinchi)
OWNER = os.getenv("OWNER_CHAT_ID", "")              # ixtiyoriy: sizning chat ID
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")  # ixtiyoriy: yangi post yaratish uchun
MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
MIN_QUEUE = int(os.getenv("MIN_QUEUE", "3"))        # navbatda kamida nechta post tursin
POST_HOUR = int(os.getenv("POST_HOUR", "19"))       # Toshkent vaqti bilan
DRY = os.getenv("DRY_RUN") == "1"

# Dozalar/kimyoviy moddalar bor yangi postlar avtomatik chiqmaydi, avval siz tasdiqlaysiz
RISKY = re.compile(r"(ml/l|g/l|\bml\b|\bgramm\b|\bdoza|insektitsid|pestitsid|gerbitsid|"
                   r"fungitsid|kuporos|bordo|\d\s?%)", re.I)

SYSTEM = (
    "Sen tajribali o'zbek bog'boni va SMM mutaxassisisan. 'Bog'bon Ustoz' Telegram kanali uchun "
    "post yozasan. Auditoriya: O'zbekistondagi bog'bonlar va gul ixlosmandlari. Ohang: do'stona, "
    "ishonchli, amaliy, sodda o'zbek tilida (lotin yozuvi). Faqat o'zbek iqlimi va mavsumiga mos, "
    "aniq va tekshirilgan maslahat ber; ishonching komil bo'lmagan narsani yozma. Kimyoviy "
    "preparatlar uchun aniq doza yozma, 'idishdagi yo'riqnomaga amal qiling' de. "
    "Matnda faqat <b> va <i> HTML teglarini ishlat. Post oxirida obunachiga savol ber. "
    "Javobni FAQAT JSON qilib ber: "
    '{"title": "...", "body": "2-3 xatboshi, kerak bo\'lsa qisqa ro\'yxat", '
    '"hashtags": ["#..", "#.."], "goal": "post maqsadi"}'
)

def now():
    override = os.getenv("NOW")
    if override:
        return datetime.strptime(override, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    return datetime.now(TZ)

def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def save_posts(posts):
    with open(POSTS_FILE, "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False, indent=2)

def tg(method, **data):
    if DRY:
        print(f"[DRY] {method}: {str(data)[:300]}")
        return {"ok": True}
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", data=data, timeout=30)
        return r.json()
    except (requests.RequestException, ValueError) as e:
        # xato matnida token bo'lishi mumkin, shuning uchun faqat xato turini qaytaramiz
        return {"ok": False, "description": f"Aloqa xatosi: {type(e).__name__}"}

def render(p):
    tags = " ".join(p.get("hashtags", []))
    return f"<b>{p['title']}</b>\n\n{p['body']}\n\n{tags}".strip()

def send(chat, text):
    res = tg("sendMessage", chat_id=chat, text=text, parse_mode="HTML",
             disable_web_page_preview=True)
    # faqat HTML xato bo'lsa, tegsiz qayta yuboramiz
    if not res.get("ok") and "parse" in res.get("description", ""):
        plain = html.unescape(re.sub(r"<[^>]+>", "", text))
        res = tg("sendMessage", chat_id=chat, text=plain, disable_web_page_preview=True)
    return res

def publish(p):
    text = render(p)
    targets = [c.strip() for c in CHANNEL.split(",") if c.strip()]
    if not targets:
        return False, {"description": "Manzil ko'rsatilmagan"}
    first = send(targets[0], text)  # asosiy manzil (kanal)
    if not first.get("ok"):
        return False, first  # kanalga tushmasa, boshqalarga yubormaymiz
    for chat in targets[1:]:
        res = send(chat, text)
        if not res.get("ok"):
            notify(f"⚠️ Qo'shimcha manzilga ({chat}) post tushmadi: {res}")
    return True, first

def notify(text):
    if OWNER:
        tg("sendMessage", chat_id=OWNER, text=text[:4000])

def generate_post(topic, today):
    prompt = (f"Bugungi sana: {today:%d.%m.%Y}. Mavzu: {topic}. "
              "Hozirgi mavsumga (O'zbekiston) mos post yoz.")
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": MODEL, "max_tokens": 1500, "system": SYSTEM,
              "messages": [{"role": "user", "content": prompt}]},
        timeout=90)
    r.raise_for_status()
    text = "".join(b.get("text", "") for b in r.json()["content"])
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text)

def next_slot(posts, today):
    last = today
    for p in posts:
        if p["status"] in ("approved", "held"):
            last = max(last, datetime.strptime(p["when"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ))
    slot = (last + timedelta(days=1)).replace(hour=POST_HOUR, minute=0, second=0, microsecond=0)
    return slot

def refill(posts, today):
    queue = [p for p in posts if p["status"] in ("approved", "held")]
    need = MIN_QUEUE - len(queue)
    if need <= 0:
        return False
    topics = load(TOPICS_FILE, [])
    changed = False
    for _ in range(need):
        counts = {t: sum(1 for p in posts if p.get("topic") == t) for t in topics}
        topic = min(topics, key=lambda t: counts[t])
        try:
            g = generate_post(topic, today)
            post = {"id": f"gen-{int(today.timestamp())}-{len(posts)}", "topic": topic,
                    "when": next_slot(posts, today).strftime("%Y-%m-%d %H:%M"),
                    "title": g["title"], "body": g["body"], "hashtags": g.get("hashtags", []),
                    "goal": g.get("goal", ""), "status": "approved"}
        except Exception as e:
            print("Generatsiya xatosi:", e)
            notify(f"⚠️ Yangi post yaratib bo'lmadi: {e}")
            break
        if RISKY.search(render(post)):
            post["status"] = "held"
            notify("🟡 Tasdiq kerak (dori/doza bor). Joylanmaydi, to'g'rilab "
                   "posts.json da status ni 'approved' qiling:\n\n" + render(post))
        posts.append(post)
        changed = True
        print("Yangi post:", post["title"], "->", post["status"])
    return changed

def main():
    if not DRY and not (BOT_TOKEN and CHANNEL):
        sys.exit("TELEGRAM_BOT_TOKEN va TELEGRAM_CHANNEL_ID kerak")
    today = now()
    posts = load(POSTS_FILE, [])
    changed = False

    due = [p for p in posts if p["status"] == "approved" and
           datetime.strptime(p["when"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ) <= today]
    due.sort(key=lambda p: p["when"])
    for p in due[:1]:  # har yurishda bittadan, kanalni to'ldirib yubormaslik uchun
        ok, res = publish(p)
        if ok:
            p["status"], p["sent_at"] = "sent", today.strftime("%Y-%m-%d %H:%M")
            print("Joylandi:", p["title"])
        else:
            p["errors"] = p.get("errors", 0) + 1
            notify(f"⚠️ Post joylanmadi: {p['title']}\n{res}")
            if p["errors"] >= 3:
                p["status"] = "failed"
        changed = True
        if not DRY:
            save_posts(posts)  # darhol saqlaymiz, keyingi xato takroriy postga olib kelmasin

    if ANTHROPIC_KEY and refill(posts, today):
        changed = True
    if changed and not DRY:
        save_posts(posts)
    print("Tayyor.", f"Vaqt: {today:%Y-%m-%d %H:%M}",
          "Navbatda:", sum(1 for p in posts if p['status'] == 'approved'))

if __name__ == "__main__":
    main()
