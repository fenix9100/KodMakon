# PySphere University Ta'lim Platformasi — Ish Jarayoni Jurnali (PROGRESS.md)

Ushbu jurnal loyiha holatini, bajarilgan ishlarni, tekshiruv natijalarini va erishilgan natijalarni to'liq qayd etadi.

---

## 1-Bosqich: Referens Saytni (https://pysphere.uz) O'rganish va Texnik Tahlil
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - `pysphere.uz` saytiga mehmon sifatida kirildi: 11 ta kitob, 257 ta bob, o'quv yo'llari, qidiruv va kurs sahifalari to'liq ochiq ekani aniqlandi.
  - Talaba kabinetiga kirish ko'zdan kechirildi (`/kirish`), telefon va parol orqali tizimga kirish mexanizmi tahlil qilindi.
  - Talaba kabineti (`/kutubxona`, `/profil`, `/faollar`, `/vazifa`, `/sinov`, `/mashq`) to'liq o'rganildi:
    - O'qishni davom ettirish kartasi (oxirgi o'qilgan kitob, bob, foiz, davom ettirish tugmasi).
    - Talaba statistikasi, nishonlar tizimi (13 ta nishon), yillik faollik xaritasi (Heatmap), qurilmalar nazorati (2 tagacha sessiya).
    - Peshqadamlar jadvali (Haftalik, Oylik, Butun davr) va jonli o'qish tasmasi.
  - Laboratoriya (`/lab`): 1125 ta masala, Python va SQL tillari, 12 ta yo'nalish, 3 ta qiyinlik, 7 xil masala formati.
  - Kod muharriri (CodeMirror 5, Python/SQL mode), "Yuritish" (Run) va "Yuborish" (Submit) tugmalari alohidaligi, ochiq va yashirin test keyslar, namuna yechimni 3-urinishdan keyin ochish qoidasi aniqlandi.
  - SQL laboratoriyasida ma'lumotlar bazasi sxemasi (`school.db`: students, teachers, courses, enrollments) va so'rov natijalarini jadvalda aks ettirish tizimi ko'rildi.
  - UI/UX dizayn elementlari: To'q ranglar palitrasi (`#0b0f19`, `#1e293b`), yorqin aksent (`#f97316`), shriftlar (`Space Grotesk`, `Inter`, `JetBrains Mono`).

---

## 2-Bosqich: Django Loyiha Arxitekturasi va Backend Dasturlash
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - Django loyihasi (`pysphere_uni`) va 6 ta modulli ilovalar yaratildi:
    - `apps.accounts` — Talaba va Admin rollari, telefon autentifikatsiyasi (`+998...`), profil, 13 ta nishon, faollik jurnali (Heatmap), qurilmalar nazorati.
    - `apps.courses` — Dinamik bo'limlar (`Section`), kurslar, kitoblar, boblar, o'quv yo'llari, qoralama/nashr statuslari, progress kuzatuvi.
    - `apps.laboratory` — Laboratoriya tillari (`LabLanguage`: Python, C++, SQL, Java, JS), masalalar, ochiq va yashirin test keyslar, namunaviy yechimlar.
    - `apps.results` — Topshiriq urinishlari tarixi, yechimlar, peshqadamlar jadvali, admin statistikasi (talaba, kurs, sana bo'yicha filtrlar).
    - `apps.sandbox` — Python, C++ va SQL uchun xavfsiz izolyatsiyalangan ijro muhiti.
    - `apps.importer` — Eski bazadan xavfsiz va idempotent import management buyrug'i.
  - PostgreSQL va SQLite sozlamalari (`pysphere_uni/settings.py`, `.env.example`).
  - To'liq o'zbek tilidagi shablonlar (Django Templates) va Bootstrap 5.3 uslubidagi zamonaviy interfeys yaratildi.

---

## 3-Bosqich: Izolyatsiyalangan Laboratoriya Sandboxini Qurish (Python, C++, SQL)
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - `apps/sandbox/runner.py` moduli yaratildi:
    - **Python Runner:** `subprocess.run` orqali izolyatsiyalangan (`-I`, `-B`) muhitda ishlaydi, timeout (4s), xotira va hajm limitlari bor.
    - **C++ Runner:** Kod avval xavfsiz vaqtinchalik katalogda kompilyatsiya qilinadi (`g++` / `clang++`). Kompilyator diagnostikasi va dastur chiqishi (stdout) qat'iy ajratilgan. Kompilyator bo'lmasa, `runtime_unavailable` holati aniq ko'rsatiladi.
    - **SQL Runner:** Har bir urinish uchun xotirada yangi `school.db` (talabalar, ustozlar, kurslar, yozilishlar) yaratiladi va so'rov bajariladi. Qatorlar tartibi faqat `check_order=True` bo'lganda tekshiriladi. So'rovdagi izohlar (`--` va `/* */`) to'g'ri tozalanadi.
  - "Yuritish" (Run) va "Yuborish" (Submit) amallari alohida ajratildi:
    - Yuritish — faqat ochiq test keyslar va ixtiyoriy kiritish bilan tekshiradi.
    - Yuborish — barcha ochiq va yashirin test keyslarni tekshiradi, urinishlar tarixini saqlaydi, foydalanuvchi progressini va nishonlarini yangilaydi.

---

## 4-Bosqich: Eski Bazani Import Qilish (Management Command)
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - `apps/importer/management/commands/import_legacy_data.py` yaratildi.
  - Funksional imkoniyatlari:
    - `--dry-run` bayrog'i (tranzaksiya orqali bazaga ta'sir qilmasdan oldindan tekshirish).
    - Idempotentlik: bir necha marta ishga tushirilganda dublikat yaratmaydi (`update_or_create` va `get_or_create`).
    - Aloqadorliklarni saqlash: Talaba -> Progress -> Urinishlar, Kitob -> Bob -> Mashq.
    - Yakuniy statistika hisoboti: nechta foydalanuvchi, bo'lim, kitob, bob, mashq va urinish qo'shilgani/yangilangani haqida aniq ma'lumot beradi.

---

## 5-Bosqich: Mobil Moslashuvchanlik Tekshiruvi (360px, 390px, 768px)
- **Holati:** BAJARILDI ✅
- **Bajarilgan tekshiruvlar:**
  - `360px`, `390px` va `768px` o'lchamlarda Playwright Chrome orqali to'liq vizual va funksional tekshiruv o'tkazildi.
  - Tekshirilgan sahifalar:
    - `/kirish/` — Forma markazlashgan, tugmalar va inputlar qulay joylashgan.
    - `/kabinet/` — Karta elementlari, 4 metrika, nishonlar, heatmap va o'qish tarixi to'liq moslashgan, gorizontal toshish yo'q.
    - `/oqish/.../` — Matn, sarlavhalar, kod bloklari (ichki gorizontal skroll), navigatsiya tugmalari to'g'ri joylashgan.
    - `/lab/begin22/` (Python) — 360px da shart -> editor -> Yuritish tugmasi -> natija bloki ketma-ketligi to'g'ri ishladi, Run bosilganda 421ms da natija chiqdi.
    - `/lab/sql-toshkent-talabalari/` (SQL) — 360px va 390px da Run bosilganda 2ms da 5 ta qatordan iborat SQL jadvali o'z konteyneri ichida muvaffaqiyatli ko'rindi.
    - `/boshqaruv/statistika/` — Admin metrikalari, filtrlar va urinishlar jadvali to'liq moslashgan.

---

## 6-Bosqich: Avtomatlashtirilgan E2E Testlar
- **Holati:** BAJARILDI ✅
- **Test natijalari:**
  - Buyruq: `.\.venv\Scripts\python.exe manage.py test tests`
  - Natija: **Ran 18 tests in 51.7s — OK** (Barcha 18 ta test muvaffaqiyatli o'tdi)
  - Tekshirilgan ssenariylar:
    1. **Ssenariy A (Flow A):** Admin yangi bo'lim yaratishi, unga kitob va bob biriktirishi, laboratoriya mashqini nashr qilishi; Talaba ushbu bob va mashqni kabinetida topishi va o'qishi.
    2. **Ssenariy B (Flow B & Sandbox):** Python (to'g'ri, xato, timeout), C++ (kompilyatsiya, xato, runtime tekshiruvi), SQL (yangi toza baza, jadval natijasi, saralash qoidasi) to'liq sinovdan o'tdi.
    3. **Admin Statistikasi & Izolyatsiya:** 1 ta talaba bitta mashq ustida 3 marta topshirganda `3 ta urinish` va `1 ta yechilgan mashq` deb hisoblanishi; Talaba boshqa talabaning natijalariga kira olmasligi (server-side HTTP 403 / filtrlash).
    4. **Baza Importi:** `--dry-run` rejimi, atomik tranzaksiya, takroriy chaqiriqda dublikat hosil bo'lmasligi va manba ko'rinishi (`[DEMO NAMUNA MA'LUMOTLARI]` vs `[HAQIQIY ESKI BAZA NUSXASI]`).
    5. **Sandbox Xavfsizligi:** `.env` fayliga kirishni bloklash, tashqi tarmoq (soket) so'rovlarini to'xtatish, subprocess yaratishni taqiqlash, xotira va vaqt chegaralari.

---

## 7-Bosqich: Ko'p Qatlamli Xavfsiz Sandbox Izolyatsiyasi (Runner)
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - `apps/sandbox/runner.py` moduli qayta loyihalandi:
    - **Windows Job Object cheklovlari (`JobObjectSandbox`):** `JOB_OBJECT_LIMIT_PROCESS_MEMORY` (128 MB), `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` (maksimal 2 ta jarayon — fork-bomb himoyasi), `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
    - **Python ichki Audit Hook (`PYTHON_GUARD_TEMPLATE`):** `sys.addaudithook` orqali tarmoq soketlari (`socket.*`), `.env` va boshqa talabalar fayllarini ochish (`open`), tashqi buyruq bajarish (`subprocess.Popen`, `os.system`) qat'iy taqiqlandi.
    - **Java Runtime integratsiyasi:** `run_java_code()` qo'shildi. `javac`/`java` bo'lmaganda talabaga tushunarli o'zbekcha xabar qaytaradi (`JDK serverda o'rnatilmagan`). Yangi bo'lim ochishdan mustaqil ajratilgan.
    - **C++ Runner:** Xavfsiz vaqtinchalik papkada kompilyatsiya qilinadi va `JobObjectSandbox` ostida ishga tushiriladi.
    - **SQL Runner:** Har bir urinish uchun xotirada toza namunaviy baza (`school.db`) hosil qilinadi, serverning asosiy bazasiga hech qanday ulanish yo'q.

---

## 8-Bosqich: PostgreSQL Aniqligi va Ma'lumotlar Bazasi Butunligi
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - `pysphere_uni/settings.py` sozlandi: `USE_SQLITE=False` bo'lganda PostgreSQL ulanishida xatolik yuz bersa, SQLite'ga yashirin o'tib ketish bekor qilindi (aniq xatolik qaytariladi).
  - Alohida test bazasi nomi belgilandi: `DATABASES['default']['TEST'] = {'NAME': 'pysphere_test_db'}`.
  - Maxfiy ma'lumotlarni (parol, to'liq ulanish satri) chiqarmaydigan `check_database` buyrug'i yaratildi (`apps/accounts/management/commands/check_database.py`).

---

## 9-Bosqich: Referens Pariteti (PySphere.uz bilan solishtirish)
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar:**
  - **Uy vazifalari (`/vazifa/`):** 12 ta vazifa, 66 ta savol, ochilish va qulflanish shartlari (`apps/courses/views.py` va `templates/courses/homework.html`).
  - **Yakuniy sinovlar (`/sinov/`):** Data Analytics, Python Muhandisligi, MLOps capstone loyihalari (`apps/courses/views.py` va `templates/courses/assessments.html`).
  - **Qidiruv teglari (`/qidiruv/`):** Ommabop kalit so'zlar bo'yicha tezkor filtrlar (`baseline`, `window function`, `docker`, `kalman filter`, `python`, `sql`, `java`).
  - **Run vs Submit hisoblagichlari:** `apps/laboratory/views.py` da "Yuritish" (Run) `is_run_only=True` bilan qayd etiladi. `apps/results/views.py` va `templates/results/admin_stats.html` da Run va Submit alohida KPI kartalarida ko'rsatiladi.

---

## 10-Bosqich: Jonli Brauzer E2E Ssenariysi va Mobil Tekshiruv
- **Holati:** BAJARILDI ✅
- **Bajarilgan tekshiruvlar:**
  - **Admin oqimi:** Admin (`+998990001122`) tizimga kirdi, "Go Dasturlash Tili" bo'limini, "Go Asoslari" kitobini, "1-bob"ni va "Go: Hello World chop etish" masalasini yaratdi.
  - **Talaba oqimi:** Talaba (`+998991112233`) tizimga kirdi, kitoblar va qidiruvdan yangi materialni topdi, o'qidi va laboratoriyaga o'tdi.
  - **Mobil ko'rinish (390x844):** Gorizontal toshish yo'q (`isOverflowing: false`, body width: 382px). Ketma-ketlik: Shart -> Kod muharriri -> Yuritish va Yuborish tugmalari -> Natijalar paneli.
  - **Kod bajarish:** Yuritish (Run) 829ms da ishladi (Urinishlar oshmadi). Yuborish (Submit) 701ms da ishladi, baholandi, "Yechilgan" deb belgilandi va talabaga +20 XP berildi.
  - **Admin statistikasi:** `/boshqaruv/statistika/` da Submit = 1, Run = 1 alohida ko'rsatildi, batafsil jadvalda Akbar Talaba urinishi to'liq aks etdi.
  - **Virtual klaviatura eslatmasi:** Headless brauzerda OS virtual klaviatura oynasi emulyatsiya qilinmaydi, biroq maydon fokuslanishi va tugmalar to'liq ochiq ekani tasdiqlandi.

---

## 11-Bosqich: OS Darajasidagi Qat'iy Sandbox, PostgreSQL Holati va Go Mashg'uloti Pariteti
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar va tekshiruvlar:**
  1. **OS darajasida xavfsiz izolyatsiya:**
     - Windows Job Object kernel ob'ekti orqali `JOB_OBJECT_LIMIT_PROCESS_MEMORY` (128 MB), `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` (maksimal 2 ta jarayon — fork-bomb himoyasi) va `JobObjectBasicUIRestrictions` (desktop, clipboard, atoms, process handles to'liq bloklangan) o'rnatildi.
     - Agar operatsion tizimda Job Object mavjud bo'lmasa yoki biriktirib bo'lmasa, kod bajarilishi darhol to'xtatilib, talabaga o'zbekcha xabar qaytariladi.
     - C++, Java va Go uchun ham kompilyatsiya, ham tayyor dastur ijrosi qat'iy Job Object konteynerida bajariladi.
     - Statik va dinamik xavfsizlik filtrlari `.env`, `db.sqlite3`, tashqi tarmoq (`socket`, `winsock`, `java.net`, `net/http`) hamda tizim chaqiriqlarini (`system()`, `Runtime.exec()`, `os/exec`) bloklaydi.
  2. **Baza tekshiruvi va PostgreSQL holati:**
     - `python manage.py check_database` buyrug'i bajarildi.
     - SQLite rejimida: `Drayver: django.db.backends.sqlite3`, ulanish muvaffaqiyatli.
     - PostgreSQL rejimida (`USE_SQLITE=False`): `Drayver: django.db.backends.postgresql`, host: `127.0.0.1:5432`.
     - Aniq to'siq aniqlandi: Windows tizimida 5432-portda PostgreSQL xizmati/konteyneri ishga tushirilmagan (`connection timeout expired`).
     - Test bazasida barcha 24 ta test xatosiz o'tdi.
  3. **Go: Hello World mashg'uloti tuzatildi:**
     - Mashg'ulotning dasturlash tili Python'dan qat'iy `go` tiliga (`LabLanguage` code='go') o'tkazildi.
     - Serverda Go muhiti bo'lmaganda Python kodini yuborib `Qabul qilindi` olish holati to'liq bartaraf etildi. Endilikda `runtime_unavailable` xolati va tushunarli o'zbekcha xabar qaytariladi.
     - Yangi `tests/test_go_task_isolation.py` (6 ta test) yozildi va umumiy testlar soni 24 taga yetkazildi (`Ran 24 tests in 35.595s — OK`).

---

## 12-Bosqich: PostgreSQL-18 Xizmati, Dinamik Izolyatsiya va Ko'p Tilli Baholash Auditi
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar va tekshiruvlar:**
  1. **PostgreSQL xizmati va Docker auditi:**
     - Tizimda mavjud xizmat aniqlandi: `postgresql-x64-18` (PostgreSQL 18.6, port 5432, superuser: postgres, joylashuvi: `C:\Program Files\PostgreSQL\18\data`).
     - Xizmat holati: `pg_ctl: no server running` (to'xtatilgan).
     - Xizmatni ishga tushirish uchun Windows Administrator huquqi talab etiladi (`net start postgresql-x64-18` -> `Access is denied`).
     - Docker tekshirildi: Docker servisi va loyihada Dockerfile/docker-compose mavjud emas.
     - Lokal `db.sqlite3` bazasi to'liq saqlanib, barcha 26 ta test xatosiz o'tdi.
  2. **Dinamik muhit darajasidagi xavfsizlik (so'zlarga bog'liq bo'lmagan):**
     - Obfuskatsiya qilingan (matnda taqiqlangan so'zlari bo'lmagan) kod bilan vaqtinchalik test fayli (`_secret_test.txt`) va lokal test TCP serveri (`127.0.0.1:<random_port>`) orqali tekshirildi.
     - Python audit hook (`sys.addaudithook`) past darajada barcha `open` va `socket.*` amallarini to'sib, `PermissionError` bilan xavfsiz to'xtatdi (`test_dynamic_obfuscated_file_access_blocked_with_temp_file` va `test_dynamic_local_test_service_connection_blocked` testlari muvaffaqiyatli o'tdi).
  3. **Ko'p tilli talaba interfeysi topshirishlari:**
     - Python: to'g'ri yechim -> `accepted` (Muvaffaqiyatli qabul qilindi, `is_passed=True`), sintaksis xatosi -> `runtime_error` (`is_passed=False`).
     - Go & Java: tizimda Go va JDK kompilyatorlari yo'qligi aniqlandi; to'g'ri va xato kodlar uchun xavfsiz tarzda `runtime_unavailable` va o'zbekcha tushuntirish xabari berildi, bazaga `is_passed=False` qayd etildi.
     - Testlar to'plami: 26 ta test (`Ran 26 tests in 41.428s — OK`).

---

## 13-Bosqich: Admin Paneli, Vazifalar va Sinovlar Unifikatsiyasi, Terminal va Kod Muharririni Tuzatish
- **Holati:** BAJARILDI ✅
- **Bajarilgan ishlar va tekshiruvlar:**
  1. **Ishlamayotgan Terminal va Kod Muharririni Tuzatish:**
     - **Muammo ildizi:** `templates/laboratory/lab_detail.html` shablonida `{% csrf_token %}` tegi yetishmasligi va `views.py` da `@ensure_csrf_cookie` bo'lmagani tufayli AJAX so'rovlari CSRF 403 xatosi bilan to'xtab qolgan; shuningdek, `execute_task_code` lug'atida yuqori darajadagi `stdout` va `stderr` maydonlari uzatilmagan.
     - **Tuzatish:** Shablonda va so'rovda CSRF token to'g'rilandi; `apps/sandbox/runner.py` da `execute_task_code` funksiyasi "Yuritish" (Run) paytida maxsus `custom_stdin` bilan alohida bir marta bajarilib, real `stdout`, `stderr`, SQL jadvallari va kompilyator xabarlarini to'g'ridan-to'g'ri terminalga chiqaradigan qilindi.
     - **Boshlang'ich kod:** Talaba masalani birinchi marta ochganda muharrir **BO'SH** ochiladi (tayyor yechim yoki javob berilmaydi). Talaba avval kod yozib saqlagan bo'lsa, o'zining kodi tiklanadi. Boshlang'ich `starter_code` dagi tayyor yechimlar olib tashlandi.
     - **Run vs Submit:** "Yuritish" (Run) urinishlar sonini oshirmaydi; "Topshirish" (Submit) barcha test keyslarni tekshiradi va urinishlar tarixini qayd etadi. Ijro muhiti mavjud bo'lmasa, talaba bahosi yoki urinishlar soni kamaytirilmaydi.
  2. **«Vazifalar» va «Sinovlar» Mantig'i Birlashtirildi:**
     - Asosiy navigatsiyadan alohida «Sinovlar» menyusi olib tashlandi. «Kitoblar», «Laboratoriya», «Vazifalar» va «Faollar» aniq ajratildi.
     - «Vazifalar» (`/vazifa/`) bo'limida barcha uy vazifalari va imtihon sinovlari birlashtirildi. Har bir kartada `[Vazifa]` yoki `[Sinov]` turi hamda `[Kodli amaliyot]` yoki `[Savol-javob test]` formati ko'rinadi.
     - Barcha mavjud sinov savollari, topshiriqlar, baholar va kurs bog'liqliklari saqlandi. Eski `/sinov/` manzili ochilsa, talaba avtomatik ravishda mos sinovlar ro'yxatiga o'tadi.
     - Kodli vazifalarda muharrir va terminal paneli, savol-javob vazifalarida esa maxsus test tanlash interfeysi va avtomatik foizli baholash ishlab turibdi.
  3. **Admin Uchun Alohida Boshqaruv Paneli (`/boshqaruv/`):**
     - Faqat administratorlar uchun mo'ljallangan to'liq boshqaruv markazi yaratildi (`apps/courses/admin_views.py`, `apps/courses/admin_urls.py`).
     - Oddiy talaba yoki mehmon `/boshqaruv/` manzilini qo'lda kiritsa ham, server `HTTP 403 Forbidden` (`PermissionDenied`) orqali kirishni rad etadi.
     - Admin bitta paneldan:
       - Kitoblarni qo'shish, tahrirlash, boblarini yozish va nashr qilish (`/boshqaruv/kitoblar/`).
       - Laboratoriya mashg'ulotlari yaratish, sharti, tili, namuna kirish-chiqish va ochiq/yashirin test keyslarini belgilash (`/boshqaruv/laboratoriya/`).
       - Vazifa yoki sinov yaratish, ularni tegishli kursga biriktirish va savollar kiritish (`/boshqaruv/vazifalar/`).
       - Talabalarning topshirgan barcha ishlarini monitoring qilish (`/boshqaruv/topshiriqlar/`).
     - Qoralama (`draft`) va nashr qilingan (`published`) holatlari aniq ajratilgan. Qoralama kontent talabalar katalogida ko'rinmaydi, nashr qilingach darhol paydo bo'ladi.
  4. **Desktop (1366x768) va Mobil (390px) UI Yaxshilandi:**
     - Universitet uslubidagi to'q akademik mavzu, yuqori kontrastli shriftlar va bitta asosiy urg'u rangi (`#f59e0b` / `#ea580c`).
     - Desktopda (1366x768) yonma-yon (split layout) shart va muharrir/terminal bir vaqtda ko'rinadi. Bob o'qishda mundarija (TOC) ochiluvchi paneli qo'shildi.
     - Mobilda (390px) bitta ustunli tartib, kod va jadvallar uchun gorizontal skroll ta'minlandi.
  5. **To'liq Test va Brauzer Tekshiruvi:**
     - Yangi `tests/test_flow_c_admin_and_tasks.py` yozildi va barcha 4 ta yangi test muvaffaqiyatli o'tdi.
     - Umumiy test to'plami: **Ran 30 tests in 48.8s — OK** (Barcha 30 ta test xatosiz o'tdi).
     - Brauzer subagenti orqali E2E ssenariylar (Talaba kirishi, 403 Forbidden tekshiruvi, laboratoriya bo'sh muharrir, custom stdin bilan Run, Submit, savol-javob topshirish, Admin paneli, mobil/desktop ko'rinish) to'liq tasdiqlandi.

---

## 14-Bosqich: Chuqur audit va tuzatishlar (2026-12-02)
- **Holati:** BAJARILDI ✅ (`Ran 87 tests — OK`)
- **Xavfsizlik:**
  - Python sandbox: talaba kodi serverdagi istalgan faylni o'chira olardi (`os.remove`), papkalarni ko'ra olardi, `ctypes` orqali himoyani chetlab o'tardi, `.venv` fayllarini qayta yozishi mumkin edi. Audit hook qayta yozildi (yozish/o'chirish faqat ish papkasida, `ctypes/_winapi/socket/subprocess` bloklangan), jarayon SUSPENDED holatda yaratilib, Job Object'ga biriktirilgandan keyin ishga tushadi, Linux'da `setrlimit`.
  - Node.js: rasmiy `--permission` rejimi + `module.registerHooks` (dinamik `import('net')` orqali tarmoqqa chiqish yopildi).
  - Go: importlar oq ro'yxati, CGO o'chirilgan. C++/Java: konteynersiz xavfsiz emas — `SANDBOX_ALLOW_NATIVE=True` bo'lmaguncha o'chirilgan.
  - SQL: cheksiz rekursiv so'rov serverni osib qo'yardi — vaqt va qatorlar chegarasi qo'shildi.
  - Login/ro'yxatdan o'tish brute-force cheklovi, kod ijrosi so'rov cheklovi, ochiq redirect (`//evil.com`), qoralama HTML materialning ochiq ko'rinishi, parol almashtirishdagi sessiya xatosi, cookie/xavfsizlik sozlamalari.
- **Mantiqiy xatolar:**
  - Kompilyator yo'q bo'lsa kodni ishga tushirmasdan "Qabul qilindi" beradigan soxta simulyator olib tashlandi.
  - Testsiz masala har qanday kodni "yechildi" deb qabul qilardi — endi hech qachon.
  - Talaba va etalon kodi bitta jarayonda ishlardi (talaba etalonni buzishi mumkin edi) — endi alohida.
  - Kodli vazifada bitta test bor edi (`print(8)` o'tib ketardi) — ko'p test (ochiq + yashirin).
  - Vazifa: urinishlar chegarasi, server taymeri, `is_open`, javoblar faqat o'tgandan/urinish tugagandan keyin ko'rinadi.
  - Bo'sh bazaga GET so'rovida demo vazifalar avtomatik qo'shilardi — olib tashlandi.
  - Haftalik/oylik reyting umumiy XP bo'yicha edi — endi XPEvent tarixi bo'yicha; XP atomar.
  - 13 nishondan 8 tasi hech qachon berilmasdi; streak faqat login'da yangilanardi.
  - Bob bir zumda oxirigacha skroll qilinsa "o'qildi" bo'lardi — minimal o'qish vaqti; sendBeacon CSRF tufayli ishlamasdi.
- **Admin kiritish:** testlar ko'p qatorli, mavjud testlarni tahrirlash, 7 format to'liq, "Etalondan to'ldirish" va "Etalonni tekshirish", noto'liq mashq avtomatik qoralamada qoladi, savollarda bo'sh variantni to'g'ri deb belgilash bloklangan.
- **Yangi:** laboratoriyada Test/Natijani ayt/Tartibga sol/Test yozing formatlari, CodeMirror muharriri (mahalliy), qoralama avtosaqlash, "Yechimni ko'rish" (ko'rilsa XP berilmaydi), mavzu filtri, sahifalash, "Mashqlar" bo'limi.
- Testlar: `tests/test_hardening_2026.py` (32 ta).

## 15-Bosqich: Nashr tugmalari, C++/Java yoqildi, Onlayn Terminal (2026-12-02)
- **Nashr qilish tugmasi**: laboratoriya, vazifa, kitob, bob, material va o'quv yo'li ro'yxatlarida holat ustunida «Nashr qilish» / «Qoralamaga» tugmasi (`admin_panel:toggle_status`, `templates/admin_panel/_status_toggle.html`). Lab va vazifa formalarida «Saqlash va nashr qilish». Lab/vazifa nashrdan oldin tekshiriladi (testlar, etalon testlardan o'tishi, ijro muhiti bor-yo'qligi) — muammo bo'lsa sababi ko'rsatiladi.
- **C++ / Java**: g++ (WinLibs, winget) va Microsoft OpenJDK 21 o'rnatildi, `.env` da `SANDBOX_ALLOW_NATIVE=True`. Kompilyatorlar server eski PATH bilan ishga tushgan bo'lsa ham standart o'rnatish papkalaridan topiladi.
  - C++ himoyasi qayta yozildi: faqat `<standart>` sarlavhalar; `#line/#embed/_Pragma/__has_include` taqiqlangan; kod `g++ -E` dan o'tkazilib, faqat talaba qismidagi identifikatorlar tekshiriladi (makros/`##` bilan aylanib o'tib bo'lmaydi); `std::remove` algoritmi ruxsat, `remove("fayl")` taqiq; statik linklash.
  - Java: JDK<=23 da JVM Security Manager (fayl/tarmoq/jarayon JVM darajasida bloklanadi), `\uXXXX` taqiq, paketlar oq ro'yxati, `javac -proc:none`.
  - `java-hello-world` mashqiga etalon yechim qo'shildi.
- **Terminal** (`/terminal/`, `apps/sandbox/views.py`): 6 til, stdin, SQL jadval ko'rinishi, Ctrl+Enter, qoralama localStorage'da, faylga yuklab olish. Login talab qilinadi, so'rovlar cheklangan, lab bilan bir xil sandbox. Haqiqiy OS shell emas (atayin).
- Testlar: `tests/test_publish_and_terminal.py` (18 ta). Jami 105 ta test — OK.

## 16-Bosqich: Til versiyalari va qo'llanma (2026-12-02)
- Terminal va laboratoriyada haqiqiy versiyalar avtomatik aniqlanadi (`runner.runtime_version`): Python 3.13.15, Node.js 24, Go 1.27, GCC 16.2, Java 21, SQLite 3.50.
- C++ standarti C++23 (`CPP_STANDARD` sozlamasi, standart `c++23`). LabLanguage nomlari yangilandi.
- Java 21 LTS atayin qoldirildi: JDK 24+ da Security Manager yo'q.
- `docs/qollanma.html` — talaba, admin (har bir maydon) va serverga joylash qo'llanmasi.

## 17-Bosqich: Yangi nom va dizayn (2026-12-02)
- Nom: **KodMakon** (`SITE_NAME` / `SITE_TAGLINE` sozlamalari, barcha shablonlar `{{ site_name }}` dan foydalanadi). SVG logotip va favicon (`static/img/`).
- Dizayn tizimi qayta yozildi (`static/css/style.css`): yorug' + qorong'i mavzu (tugma bilan, qurilma sozlamasidan boshlanadi, miltillashsiz), indigo brend rangi, lokal shriftlar (Inter, Plus Jakarta Sans, JetBrains Mono — Google CDN olib tashlandi). Bootstrap utilitlari (bg-dark, text-light, border-secondary...) mavzuga moslashtirildi — eski shablonlar ham ishlaydi.
- Mobil: pastki navigatsiya paneli (Kitoblar, Lab, Vazifalar, Kabinet/Boshqaruv/Kirish, Menyu) + pastdan ochiladigan menyu; laboratoriyada «Masala/Kod/Natija» yopishqoq paneli; terminalda suzuvchi ▶ tugmasi; barmoq uchun 42px tugmalar, iOS zoom'siz 16px inputlar, safe-area.
- Tuzatildi: `overflow-x: hidden` sababli `position: sticky` (yuqori menyu) ishlamas edi → `overflow-x: clip`. Kompyuterda navbar o'ngdan kesilib qolardi.
- Xavfsizlik: login sahifasidagi demo parollar endi faqat `DEBUG=True` da ko'rinadi.
- Kod muharriri va terminal ikkala mavzuda ham qorong'i (`data-theme="dark"` bilan mahalliy).
- Testlar: `tests/test_design_brand.py` (5 ta). Jami 110 ta — OK.

## 18-Bosqich: Dizayn tuzatishlari, kitob yuklash, o'quv yo'llari (2026-12-02)
- **Dizayn**: havolalar ostidagi chiziqlar olib tashlandi (faqat matn ichidagi havolalarda nozik chiziq). Tugmalar qayta ishlandi: asosiy — gradient, outline-* — tonal (yumshoq fon), bir xil balandlik/burchak, holatlar. Segmentli filtr guruhlari.
- **Pastki panel (Telegram uslubi)**: ekran chetidan ajralgan suzuvchi kapsula, shisha (blur) fon, faol tab ortida siljuvchi «pill» (animatsiya), faol ikonka to'ldiriladi; «Menyu» varag'i — profil kartasi, rangli ikonkali plitkalar va ro'yxat. Tuzatildi: global `nav{width:100%}` kapsulani ekrandan chiqarib yuborardi.
- **Kitob yuklash**: kitob formasida bir nechta faylni sudrab tashlab yuklash; turi fayl ichidagi imzo bo'yicha avtomatik aniqlanadi (`services.detect_material_type`), soxta/xavfli fayllar rad etiladi. Materiallar sahifasida «Tez yuklash», material formasida «Avtomatik aniqlash» va sarlavha fayl nomidan.
- **Ko'ruvchilar**: PDF — PDF.js (lokal, telefonda ham ishlaydi; avval `<embed>` Android'da bo'sh chiqardi); PPTX — rasmlari bilan suriladigan slaydlar, to'liq ekran, izohlar (avval shablon `slide.html` kutgani uchun slaydlar umuman ko'rinmas edi); HTML — skriptlarga ruxsat, lekin `allow-same-origin` siz (sessiyaga kira olmaydi), tarmoq yopiq.
- **O'quv yo'llari**: talaba uchun kartalar + alohida yo'l xaritasi (`/yollar/<slug>/`, timeline, keyingi qadam). Admin uchun konstruktor: qidirib qo'shish, sudrab tartiblash (sichqoncha/barmoq), majburiy/ixtiyoriy, kitob bilan birga uning lab/vazifalari, hammasi bitta saqlashda. JS ishlamasa qadamlar o'chib ketmaydi (`builder` bayrog'i).
- Testlar: `test_book_upload.py` (9), `test_path_builder.py` (6). Jami 125 ta — OK.

## 19-Bosqich: Frontend qayta dizayni — sidebar, pastki navigatsiya, uz/en/ru (2026-12-02)
- Qobiq: kompyuterda guruhlangan chap sidebar (O'qish / Amaliyot / Hamjamiyat / Boshqaruv), joriy bo'lim ajratilgan, yig'iladigan (ikonkali rejim, kod muharririga joy); yuqori panelda qidiruv, til, mavzu. `static/css/shell.css`, `static/js/shell.js`.
- Telefon: pastki panel — Bosh sahifa · Yo'llar · Lab · Vazifalar · Profil (admin: Boshqaruv, mehmon: Kirish); ichki sahifalarda ota bo'lim faol; qolgan bo'limlar yuqoridagi ☰ menyuda. Safe-area, kontent ostida joy, ekran klaviaturasi ochilganda panel yashiriladi.
- i18n: loyihada tarjima yo'q edi — infratuzilma qo'shildi (LANGUAGES uz/en/ru, `set_language`, cookie asosida; brauzer tiliga qaralmaydi). Qobiq va holat matnlari tarjima qilindi; `scripts/build_translations.py` (.po/.mo, gettext'siz; tarjimasi yo'q matn bo'lsa xato beradi). Sahifa ichidagi mavjud matnlar hali faqat o'zbekcha.
- Holatlar: `.state` komponenti, 403/404/500 qayta yozildi, mavjud bo'sh holatlar yagona ko'rinishga.
- Tekshiruv: 320/375/430 px (uz/en/ru, talaba/mehmon/admin) — gorizontal toshish 0; pastki panel elementlari bosib tekshirildi. `collectstatic` (DEBUG=False) — 168 fayl, `check --deploy` faqat muhit ogohlantirishlari. Testlar: `test_shell_i18n.py` (7). Jami 132 ta — OK.
