# ttt_bot — بات بازی‌های گروهی (سنگ‌کاغذ‌قیچی، دوز، دوز چهارتایی)

## اجرای بات
    python main.py

## اجرای تست‌ها
    pip install -r requirements-dev.txt
    python -m pytest

## ساختار
- games/      منطق خالص بازی‌ها (بدون تلگرام): rps، tictactoe، connect_four، series (چنددوری) + registry
- views/      متن و دکمه‌ی هر بازی
- handlers/   هندلرهای تلگرام
- services/   GameManager (نشست‌ها)، janitor (پاکسازی)، persistence (اتصال به دیتابیس)
- storage/    SQLite: مهاجرت‌ها، نشست‌ها، نتایج و جدول امتیاز
- deploy/     فایل‌های دیپلوی (راهنما: DEPLOY.md)

## اضافه کردن بازی جدید
1. منطق خالص بازی: games/<name>.py (ارث‌بری از BaseGame؛ play, result, to_dict, from_dict)
2. ثبت در games/registry.py (یه GameSpec؛ اگه جدول اختصاصی می‌خواد، migrations با پیشوند آیدی بازی)
3. نمایش: views/<name>.py و ثبت در views/__init__.py
4. دکمه‌ها: keyboards.py
