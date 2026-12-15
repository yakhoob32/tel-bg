# دیپلوی بات

## تصمیم: Polling روی یه VPS کوچیک (Webhook لازم نیست)

| | Polling (انتخاب ما) | Webhook |
|---|---|---|
| نیاز | فقط یه سرور با اینترنت | دامنه + گواهی HTTPS + پورت باز |
| پیچیدگی | خیلی کم | بیشتر (nginx/پروکسی، گواهی) |
| سرعت و ظرفیت | برای هزاران گروه هم کافیه | کمی بهتر، ولی برای ما بی‌تاثیر |
| وقتی مناسبه | شروع و تا چند هزار گروه | وقتی چند سرور یا ترافیک خیلی زیاد داری |

بات همین الان با Polling کامل کار می‌کنه و ذخیره‌ی SQLite باعث می‌شه ریستارت مشکلی نسازه.
اگه روزی لازم شد، فقط بخش `start_polling` توی `main.py` عوض می‌شه و بقیه‌ی کد دست نمی‌خوره.

**سرور:** یه VPS با ۵۱۲ مگابایت تا ۱ گیگ رم کافیه (بات خیلی سبکه). سرور باید **خارج از ایران** باشه
تا تلگرام مستقیم و بدون فیلترشکن وصل بشه (پس `PROXY_URL` توی `.env` خالی می‌مونه).

## روش ۱: systemd (ساده‌ترین روی Ubuntu/Debian)

```bash
# روی سرور
sudo adduser --system --group --home /opt/ttt_bot bot
sudo apt install -y python3-venv
# فایل‌های پروژه رو (بدون .venv و .env) توی /opt/ttt_bot بریز، بعد:
cd /opt/ttt_bot
sudo -u bot python3 -m venv .venv
sudo -u bot .venv/bin/pip install -r requirements.txt
sudo -u bot cp .env.example .env && sudo -u bot nano .env      # توکن رو بذار
sudo cp deploy/ttt-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ttt-bot
```

دستورات روزمره:
```bash
sudo systemctl status ttt-bot          # وضعیت
sudo journalctl -u ttt-bot -f          # لاگ زنده
tail -f /opt/ttt_bot/bot.log           # لاگ فایل (چرخشی)
sudo systemctl restart ttt-bot         # ریستارت (بازی‌ها بعدش ادامه پیدا می‌کنن)
```

## روش ۲: Docker

```bash
cp .env.example .env && nano .env      # توکن
docker compose up -d --build
docker compose logs -f
```
دیتابیس توی پوشه‌ی `./data` روی سرور می‌مونه، پس با بازسازی کانتینر هم از بین نمیره.

## آپدیت بات

1. فایل‌های جدید رو جایگزین کن (`.env` و پوشه‌ی `data/` رو دست نزن).
2. `sudo systemctl restart ttt-bot` (یا `docker compose up -d --build`).
3. مهاجرت‌های دیتابیس خودکار اعمال می‌شن و لابی‌ها و بازی‌های در جریان برمی‌گردن.

## بکاپ دیتابیس

دیتابیس یه فایل واحد (`data/bot.db`) ـه. بکاپ امن (حتی وقتی بات روشنه):
```bash
python3 -c "import sqlite3; s=sqlite3.connect('data/bot.db'); d=sqlite3.connect('data/backup.db'); s.backup(d); d.close(); s.close()"
```
می‌تونی با `cron` روزی یه بار اجراش کنی و `backup.db` رو جایی دیگه کپی کنی.
نتیجه‌ی بازی‌ها (برای امتیازدهی آینده) توی همین فایل جمع می‌شه، پس بکاپ ارزش داره.

## بعد از دیپلوی توی گروه چک کن

1. بات رو به گروه اضافه کن و بهش یه بار ادمین بده (اختیاریه، ولی متن «پنل بازی» بدون Privacy Mode خاموش یا ادمین بودن دیده نمی‌شه).
2. به‌عنوان ادمین گروه بزن `/check`؛ بات وضعیت خودش رو می‌گه.
3. یه بازی شروع کن، بات رو ریستارت کن و ببین همون بازی ادامه پیدا می‌کنه.
