# KodMakon — Universitet dasturlash va masofaviy ta'lim platformasi

Ushbu platforma universitet masofaviy ta'lim jarayonini avtomatlashtirish, ochiq kitoblar katalogi, izolyatsiyalangan laboratoriya (Python, C++, SQL, Java), mustaqil uy vazifalari va sinovlar hamda chuqur admin monitoringini ta'minlash uchun ishlab chiqilgan.

Referens arxitektura: [https://pysphere.uz](https://pysphere.uz).

---

## 🚀 Texnologiyalar Stoki
- **Backend:** Python 3.13, Django 6.1 (Modulli ilovalar: `accounts`, `courses`, `laboratory`, `results`, `sandbox`, `importer`)
- **Baza:** PostgreSQL 18 (Lokal mustaqil test va ishlab chiqish uchun SQLite avtomatik fallback qo'llab-quvvatlanadi)
- **Frontend:** Django Templates, Bootstrap 5.3, Bootstrap Icons, Custom CSS (`Space Grotesk`, `Inter`, `JetBrains Mono`), JavaScript (qo'shimcha Node.js frontend serveri talab etilmaydi)
- **Ijro Sandboxi:** Windows Job Object (ctypes) va Python Audit Hook (`sys.addaudithook`) asosidagi ko'p qatlamli xavfsiz izolyatsiya:
  - Loyihaning `.env` fayli, maxfiy kalitlar va asosiy bazaga kirish to'liq bloklangan
  - Tashqi tarmoq (`socket.*`) va yangi jarayonlar (`subprocess`, `os.system`) taqiqlangan
  - Resurs limitlari: Xotira (128 MB), jarayonlar soni (max 2), vaqt (4 soniya), chiqish hajmi (64 KB)
- **Til:** To'liq o'zbek tilidagi interfeys

---

## 💻 Windows PowerShell Uchun Aniq Ishga Tushirish Buyruqlari

Quyidagi buyruqlarni Windows PowerShell terminalida ketma-ket bajaring:

### 1. Loyiha papkasiga o'tish va Virtual Muhitni (venv) Yaratish
```powershell
# Loyiha papkasiga o'ting
cd "c:\Users\FeNiX\OneDrive\Рабочий стол\pysphere.uz"

# Python virtual muhitini yaratish
python -m venv .venv

# Virtual muhitni faollashtirish
.\.venv\Scripts\Activate.ps1
```

### 2. Zarur Kutubxonalarni O'rnatish
```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Konfiguratsiyani (.env) Sozlash
Loyiha papkasida `.env.example` faylidan nusxa olib `.env` yarating:
```powershell
Copy-Item .env.example .env
```
`.env` faylida quyidagi asosiy parametrlar mavjud:
```env
SECRET_KEY=django-insecure-university-key-demo-xyz123
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

# PostgreSQL sozlamalari (USE_SQLITE=False bo'lganda ishlatiladi)
DB_ENGINE=django.db.backends.postgresql
DB_NAME=pysphere_db
DB_USER=postgres
DB_PASSWORD=your_password_here
DB_HOST=127.0.0.1
DB_PORT=5432
TEST_DB_NAME=pysphere_test_db

# Lokal test uchun:
USE_SQLITE=True

EXECUTION_TIMEOUT_SECONDS=4
MAX_MEMORY_MB=128
MAX_OUTPUT_BYTES=65536
```

### 4. PostgreSQL Servisini Windows'da Tayyorlash va Ishga Tushirish
Agar PostgreSQL'dan foydalanmoqchi bo'lsangiz:
```powershell
# 1. PostgreSQL Windows xizmati holatini tekshirish
Get-Service -Name "*postgres*"

# 2. Xizmat to'xtab turgan bo'lsa, Administrator huquqi bilan ishga tushirish:
Start-Service -Name "postgresql-x64-18"

# 3. PostgreSQL da asosiy va test bazalarini yaratish:
# psql -U postgres -c "CREATE DATABASE pysphere_db;"
# psql -U postgres -c "CREATE DATABASE pysphere_test_db;"

# 4. .env faylida USE_SQLITE=False qilib sozlang.
```
> [!IMPORTANT]
> **Yashirin o'tmaslik kafolati:** Agar `.env` faylida `USE_SQLITE=False` (PostgreSQL) tanlangan bo'lsa va PostgreSQL serveri ishlamayotgan yoki xato parol berilgan bo'lsa, tizim HECH QACHON yashirincha SQLite'ga o'tib ketmaydi — darhol aniq ulanish xatosini xabarlaydi.

### 5. Amaldagi Bazani Xavfsiz Tekshirish (Parolsiz)
Parollar va ulanish satrlarini oshkor qilmasdan, amaldagi baza drayveri va ulanish holatini tekshirish uchun maxsus boshqaruv buyrug'i yaratilgan:
```powershell
.\.venv\Scripts\python.exe manage.py check_database
```
*Chiqish namunasi:*
```
=== MA'LUMOTLAR BAZASI HOLATI TEKSHIRUVI ===
Drayver (Engine): django.db.backends.sqlite3 (yoki postgresql)
Baza nomi:       .../db.sqlite3
Baza turi:       SQLite (Lokal fayl) / PostgreSQL (Relyatsion server)
[NATIJA] Ma'lumotlar bazasiga ulanish MUVAFFAQIYATLI o'rnatildi! ✅
```

### 6. Migratsiyalarni Qo'llash
```powershell
.\.venv\Scripts\python.exe manage.py migrate
```

### 7. Boshlang'ich Nishonlar, Admin va Demo Talabani Yaratish
```powershell
.\.venv\Scripts\python.exe manage.py seed_badges
```
Bu buyruq quyidagi sinov hisoblarini tayyorlaydi:
- **Admin:** Telefon: `+998990001122` | Parol: `Admin123!`
- **Talaba:** Telefon: `+998991112233` | Parol: `Talaba123!`

### 8. Ma'lumotlarni Import Qilish (Management Command)
Buyruq avtomatik ravishda demo ma'lumotlar bilan haqiqiy ishlab chiqarish nusxasini ajratadi:
```powershell
# Demo namunasini tekshirish (Dry-run: bazaga yozmaydi)
.\.venv\Scripts\python.exe manage.py import_legacy_data --dry-run

# Demo namunasini bazaga saqlash
.\.venv\Scripts\python.exe manage.py import_legacy_data

# Haqiqiy eski MySQL yoki PostgreSQL bazasi nusxasini import qilish:
# .\.venv\Scripts\python.exe manage.py import_legacy_data --file "C:\path\to\production_dump.json" --dry-run
# .\.venv\Scripts\python.exe manage.py import_legacy_data --file "C:\path\to\production_dump.json"
```

### 9. Barcha Avtomatlashtirilgan Testlarni Bajarish
```powershell
.\.venv\Scripts\python.exe manage.py test tests
```
*Barcha 19 ta integratsion va xavfsizlik testlari to'liq o'tadi:*
- Ssenariy A (Admin yangi bo'lim yaratishi -> Talaba uni topishi)
- Ssenariy B (Python, C++, SQL to'g'ri, xato va timeout holatlari)
- Sandbox Security (Loyiha `.env` ni o'qishni bloklash, tarmoq ulanishlarini bloklash, subprocess yaratishni bloklash)
- Admin statistikasi (3 submit urinish = 1 yechilgan mashq qoidasi, Run vs Submit alohida hisoblagichlari)
- Server-side xavfsizlik izolyatsiyasi (Talaba boshqa talaba natijalariga kira olmasligi)
- Baza importi (Dry-run, atomik tranzaksiya va dublikat yaratmaslik)

### 10. Serverni Ishga Tushirish
```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```
Brauzerda oching: `http://127.0.0.1:8000/`

---

## 📋 Asosiy Sahifalar va Yo'nalishlar (Sitemap)

| URL Yo'li | Nomi | Ruxsat | Tavsif |
| :--- | :--- | :--- | :--- |
| `/` yoki `/kitoblar/` | Kitoblar Katalogi | Ochiq (Mehmon/Talaba) | Barcha o'quv yo'nalishlari, kitoblar va boblar ro'yxati |
| `/oqish/<book>/<ch>/` | Bob O'qish | Ochiq / Talaba | Nazariya, xulosa, talaba ishi va laboratoriya havolasi |
| `/yollar/` | O'quv Yo'llari | Ochiq | Bosqichma-bosqich o'quv yo'nalishlari xaritasi |
| `/qidiruv/` | Qidiruv | Ochiq | Mashhur teglar (baseline, docker, SQL...), kitoblar va laboratoriya bo'yicha qidiruv |
| `/vazifa/` | Uy Vazifalari | Ochiq / Talaba | 11+ vazifa, 66 ta avtomatik savol, bloklash mezonlari |
| `/sinov/` | Sinovlar & Capstone | Ochiq / Talaba | Kurs yakuniy imtihonlari va amaliy loyihalar |
| `/kirish/` | Kirish | Ochiq | Telefon raqami (`+998...`) va parol orqali autentifikatsiya |
| `/kabinet/` | Talaba Kabineti | Faqat Talaba | Davom ettirish kartasi, 4 ta metrika, 13 ta nishon, heatmap |
| `/profil/` | Profil & Sozlamalar | Faqat Talaba | Shaxsiy ma'lumotlar, parol, qurilmalar nazorati (max 2) |
| `/lab/` | Laboratoriya | Faqat Talaba | Masalalar katalogi (Python, C++, SQL, Java) |
| `/lab/<slug>/` | Laboratoriya Muhiti | Faqat Talaba | CodeMirror muharrir, test keyslar, sxema, Yuritish va Yuborish |
| `/natijalarim/` | Mening Natijalarim | Faqat Talaba | Shaxsiy urinishlar tarixi (serverda qat'iy izolyatsiya qilingan) |
| `/faollar/` | Faollar Jadvali | Faqat Talaba | Peshqadamlar reytingi (Haftalik, Oylik, Butun davr) |
| `/boshqaruv/statistika/`| Admin Statistikasi | Faqat Admin | Talaba, kurs, sana filtrlari, Submit va Run alohida hisoblagichlari |
| `/admin/` | Django Admin | Faqat Admin | Dinamik bo'limlar (Java va h.k.), kitoblar va masalalarni boshqarish |

---

## 🛡️ Laboratoriya Xavfsizligi va Sandbox Qoidalari

1. **Python Sandbox:**
   - `subprocess.Popen` orqali tozalangan muhitda (`get_clean_env()`) ishlaydi.
   - `sys.addaudithook` orqali tizim va loyiha darajasida bloklash:
     * `.env`, `db.sqlite3` yoki loyiha papkasidagi har qanday faylga kirish taqiqlangan (`PermissionError`).
     * `socket.*` orqali tashqi internet yoki lokal portlarga ulanish taqiqlangan (`PermissionError`).
     * `subprocess.Popen`, `os.system` chaqiriqlari taqiqlangan (`PermissionError`).
2. **Windows Job Object (Cheklovlar):**
   - Windows yadrosi darajasida `JOB_OBJECT_LIMIT_PROCESS_MEMORY` orqali maksimal 128 MB xotira chegaralangan.
   - `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` orqali maksimal 2 ta jarayon belgilangan (fork-bomb xujumidan himoya).
   - `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` orqali jarayon yopilganda barcha avlod jarayonlar zudlik bilan yo'q qilinadi.
3. **C++ Ijrosi:**
   - Kod vaqtinchalik xavfsiz papkada `g++`/`clang++` bilan kompilyatsiya qilinadi.
   - Kompilyator diagnostikasi va dastur stdout'i alohida ko'rsatiladi.
   - Serverda kompilyator bo'lmasa, `runtime_unavailable` holati tushunarli o'zbekcha bildiriladi.
4. **Java Ijrosi:**
   - Admin paneldan yangi "Java" bo'limi yaratish kod o'zgartirmasdan amalga oshiriladi.
   - Java ijro muhiti (`javac`/`java`) serverda mavjud bo'lsa, xavfsiz Job Object ostida ishlaydi; agar JDK o'rnatilmagan bo'lsa, talabaga aniq `runtime_unavailable` bildirishnomasi qaytariladi.
5. **SQL Ijrosi:**
   - Har bir so'rov yangi yaratilgan xotiradagi izolyatsiyalangan namunaviy bazada (`school.db`) ishlaydi.
   - Faqat `SELECT` va `WITH` so'rovlariga ruxsat beriladi, izohlar (`--`, `/* */`) tozalanadi.
   - Qatorlar tartibi faqat `sql_check_order=True` bo'lganda hisobga olinadi.
6. **Umumiy Cheklovlar:**
   - Har bir urinish uchun 4 soniya vaqt limiti va 64 KB maksimal chiqish hajmi belgilangan.
   - Agar himoyalangan muhit ishga tusha olmasa, kod bajarilmaydi: *"Himoyalangan ijro muhitini ishga tushirib bo'lmadi. Xavfsizlik talablariga ko'ra kod ijrosi to'xtatildi."*

---

## 📊 Admin Statistikasi va Hisob-kitob Mantiqi

- **Submit vs Run alohida hisobi:**
  - `Yuborish (Submit)` — rasmiy baholash urinishi (`is_run_only=False`), urinishlar sonini oshiradi, test keyslarni to'liq tekshiradi va progressga yoziladi.
  - `Yuritish (Run)` — sinov urinishi (`is_run_only=True`), ochiq testlar bilan darhol natijani ko'rsatadi, rasmiy urinish hisobiga ta'sir qilmaydi, lekin admin statistikasida alohida metrika sifatida qayd etiladi.
- **3 ta urinish qoidasi:**
  - Bitta talaba 1 ta mashq ustida 3 marta topshirish qilsa: **Jami topshirishlar: 3 ta**, **Muvaffaqiyatli yechilgan mashqlar: 1 ta**.
