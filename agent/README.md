# Bog'bon Ustoz agenti — o'rnatish (taxminan 15 daqiqa)

## 1. Bot yaratish
1. Telegramda @BotFather → /newbot → token oling.
2. Kanalingizga botni **admin** qiling (post yuborish huquqi bilan).
3. Kanal ID: ochiq kanal bo'lsa `@kanal_nomi`.
4. (Ixtiyoriy) @userinfobot ga yozib o'z chat ID ingizni oling, bot sizga ogohlantirish yuboradi.
   Avval botga o'zingiz /start bosing.

## 2. GitHub
1. github.com da **private** repo oching, shu papkadagi hamma fayllarni yuklang (`.github` papkasi bilan).
2. Settings → Secrets and variables → Actions → New repository secret:
   - TELEGRAM_BOT_TOKEN
   - TELEGRAM_CHANNEL_ID
   - OWNER_CHAT_ID (ixtiyoriy)
   - ANTHROPIC_API_KEY (ixtiyoriy; bo'lsa agent o'zi yangi post yozadi)
3. Actions bo'limida workflow ni yoqing va "Run workflow" bilan sinab ko'ring.

## 3. Qanday ishlaydi
- Har 30 daqiqada agent `posts.json` ni tekshiradi, vaqti kelgan postni kanalga chiqaradi (Toshkent vaqti).
- Navbatda 3 tadan kam post qolsa, Claude `topics.json` dagi mavzulardan yangi post yozib, har kuni 19:00 ga qo'yadi.
- Dori/doza/kimyoviy modda bor yangi postlar **avtomatik chiqmaydi** (status `held`), sizga xabar keladi.
  Tekshirib, `posts.json` da `"status": "approved"` qilsangiz chiqadi.
- Postni to'xtatish: statusni `"paused"` qiling. Mavzu qo'shish: `topics.json`.

## 4. Sinash
Kompyuterda: `DRY_RUN=1 NOW="2026-12-21 19:05" python agent.py` (hech narsa yuborilmaydi).
