"""
KodMakon — Idempotent Demo Ma'lumotlarni Yuklash Buyrug'i (seed_demo_data).

Ishlatish:
  1) Mavjud bazaga dublikatsiz qo'shish / yangilash:
     python manage.py seed_demo_data

  2) Bazani zaxiralab, eski ma'lumotlarni tozalab va boshidan yaratish:
     python manage.py seed_demo_data --reset --yes-i-know
"""
import os
import shutil
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User, UserDevice, Badge, UserBadge, DailyActivity
from apps.accounts.management.commands.seed_badges import DEFAULT_BADGES
from apps.courses.models import (
    Section, Course, Book, Chapter, Material, MaterialType,
    LearningPath, LearningPathItem, LearningPathStep,
    UserChapterProgress, UserMaterialProgress, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission,
    AssignmentType, SubmissionFormat, AssignmentTestCase,
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.results.models import Submission, UserTaskProgress


class Command(BaseCommand):
    help = "Ochiq litsenziyali kitoblar, o'quv yo'llari, 6 til bo'yicha laboratoriyalar, vazifalar va demo akkauntlarni dublikatsiz (idempotent) yuklaydi."

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help="Eski kitoblar, o'quv yo'llari, laboratoriyalar, vazifalar va akkauntlarni tozalab, boshidan yaratish (avval zaxira nusxa oladi).",
        )
        parser.add_argument(
            '--yes-i-know',
            action='store_true',
            help="--reset bilan ishchi bazadagi ma'lumotlarni tozalashni tasdiqlash bayrog'i.",
        )
        parser.add_argument(
            '--no-backup',
            action='store_true',
            help="Zaxira nusxa olishni o'tkazib yuborish (faqat avtomatlashtirilgan testlar uchun).",
        )

    def _backup_database(self):
        base_dir = Path(settings.BASE_DIR)
        db_path = Path(settings.DATABASES['default']['NAME'])
        media_root = Path(getattr(settings, 'MEDIA_ROOT', base_dir / 'media'))
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_dir = base_dir / f"backup_demo_{ts}"
        backup_dir.mkdir(parents=True, exist_ok=True)

        if db_path.exists() and str(db_path) != ':memory:':
            shutil.copy2(db_path, backup_dir / db_path.name)
            self.stdout.write(self.style.SUCCESS(f"Zaxira nusxa olindi: {backup_dir / db_path.name}"))

        if media_root.exists() and any(media_root.iterdir()):
            shutil.copytree(media_root, backup_dir / 'media', dirs_exist_ok=True)
            self.stdout.write(self.style.SUCCESS(f"Media zaxira nusxasi olindi: {backup_dir / 'media'}"))

        return backup_dir

    def _wipe_existing_data(self):
        # Bog'liqlik tartibida tozalash
        Submission.objects.all().delete()
        UserTaskProgress.objects.all().delete()
        AssignmentSubmission.objects.all().delete()
        AssignmentQuestion.objects.all().delete()
        Assignment.objects.all().delete()
        TaskTestCase.objects.all().delete()
        LabTask.objects.all().delete()
        LearningPathStep.objects.all().delete()
        LearningPathItem.objects.all().delete()
        LearningPath.objects.all().delete()
        UserMaterialProgress.objects.all().delete()
        UserChapterProgress.objects.all().delete()
        Material.objects.all().delete()
        Chapter.objects.all().delete()
        Book.objects.all().delete()
        Course.objects.all().delete()
        Section.objects.all().delete()
        UserBadge.objects.all().delete()
        DailyActivity.objects.all().delete()
        UserDevice.objects.all().delete()
        Session.objects.all().delete()
        User.objects.all().delete()
        self.stdout.write(self.style.WARNING("Eski ma'lumotlar tozalandi."))

    def handle(self, *args, **options):
        do_reset = options['reset']
        confirmed = options['yes_i_know']
        no_backup = options['no_backup']

        if do_reset:
            if not confirmed:
                raise CommandError(
                    "Xavfsizlik himoyasi: --reset ishchi bazadagi ma'lumotlarni tozalaydi. "
                    "Davom etish uchun --yes-i-know bayrog'ini ham ko'rsating."
                )
            if not no_backup:
                self._backup_database()

        with transaction.atomic():
            if do_reset:
                self._wipe_existing_data()

            # 0. Nishonlar (Badges — eski akkauntlarni yaratmasdan faqat nishonlar)
            for b in DEFAULT_BADGES:
                Badge.objects.update_or_create(
                    slug=b["slug"],
                    defaults={
                        "name": b["name"],
                        "description": b["description"],
                        "target_count": b["target_count"],
                        "icon": b["icon"],
                    },
                )

            # 1. Dasturlash tillari (6 ta qo'llab-quvvatlanadigan til)
            langs = self._seed_languages()

            # 2. Bo'limlar va Kurslar
            sections, courses = self._seed_sections_and_courses()

            # 3. Ochiq litsenziyali kitoblar (7 ta), Boblar (17 ta) va Qo'shimcha Materiallar (4 ta)
            books, materials = self._seed_books_chapters_materials(langs, sections, courses)

            # 4. Laboratoriya mashqlari (6 til x 3 = 18 ta, Oson/O'rta/Qiyin + Test keyslar)
            labs = self._seed_labs(langs, sections, books)

            # 5. Vazifalar va Sinovlar (12 ta: Quiz + Kodli amaliyot, barcha darajalar)
            assignments = self._seed_assignments(langs, sections, courses, books)

            # 6. O'quv yo'llari (3 ta to'liq yo'l: kitob + material + lab + vazifa bosqichlari)
            paths = self._seed_learning_paths(langs, sections, books, materials, labs, assignments)

            # 7. Demo Admin va Talaba akkauntlari (hamda faol talabaning namuna progressi)
            users = self._seed_demo_accounts(books, materials, labs, assignments)

        self.stdout.write(self.style.SUCCESS(
            f"Demo ma'lumotlar muvaffaqiyatli yuklandi (idempotent): "
            f"{len(langs)} til, {len(sections)} bo'lim, {len(books)} kitob, "
            f"{Chapter.objects.count()} bob, {len(materials)} material, "
            f"{len(paths)} o'quv yo'li, {len(labs)} laboratoriya, "
            f"{len(assignments)} vazifa/sinov, {len(users)} demo akkaunt."
        ))

    def _seed_languages(self):
        specs = [
            ('python', 'Python 3.13', LabLanguage.Status.ACTIVE, 'python', 1),
            ('javascript', 'JavaScript (Node.js 24)', LabLanguage.Status.ACTIVE, 'javascript', 2),
            ('sql', 'SQL (SQLite)', LabLanguage.Status.ACTIVE, 'sql', 3),
            ('cpp', 'C++23', LabLanguage.Status.ACTIVE, 'cpp', 4),
            ('java', 'Java 21 LTS', LabLanguage.Status.ACTIVE, 'java', 5),
            ('go', 'Go 1.27', LabLanguage.Status.ACTIVE, 'go', 6),
        ]
        result = {}
        for code, name, status, mode, order in specs:
            obj, _ = LabLanguage.objects.update_or_create(
                code=code,
                defaults={'name': name, 'status': status, 'editor_mode': mode, 'order': order},
            )
            result[code] = obj
        return result

    def _seed_sections_and_courses(self):
        sec_specs = [
            ('python', 'Python Dasturlash', "Algoritmik fikrlash, funksiyalar va backend asoslari.", 'bi-filetype-py', 'python', 1),
            ('javascript', 'JavaScript va Web', "Zamonaviy ES6+, funksional dasturlash va Node.js asoslari.", 'bi-filetype-js', 'javascript', 2),
            ('sql', "Ma'lumotlar Bazasi va SQL", "Relatsion model, SELECT, JOIN va agregatsiya so'rovlari.", 'bi-database', 'sql', 3),
            ('cpp', 'C++ va Algoritmlar', "Yuqori unumdorlikdagi tizimli dasturlash va xotira boshqaruvi.", 'bi-cpu', 'cpp', 4),
            ('java', 'Java Muhandisligi', "Obyektga yo'naltirilgan dasturlash (OOP) va korporativ tizimlar.", 'bi-cup-hot', 'java', 5),
            ('go-lang', 'Go (Golang) Asoslari', "Bulutli mikroservislar va parallellik uchun zamonaviy til.", 'bi-lightning-charge', 'go', 6),
        ]
        sections = {}
        for slug, name, desc, icon, hint, order in sec_specs:
            obj, _ = Section.objects.update_or_create(
                slug=slug,
                defaults={
                    'name': name, 'description': desc, 'icon': icon,
                    'execution_language_hint': hint, 'order': order, 'is_active': True,
                },
            )
            sections[slug] = obj

        course_specs = [
            ('python-backend-course', 'Python Backend va Ma\'lumotlar Muhandisligi', 'python', 1),
            ('js-web-course', 'Zamonaviy JavaScript va Web Dasturlash', 'javascript', 2),
            ('systems-engineering-course', 'Tizimli Dasturlash (C++, Java, Go)', 'cpp', 3),
        ]
        courses = {}
        for slug, title, sec_key, order in course_specs:
            obj, _ = Course.objects.update_or_create(
                slug=slug,
                defaults={
                    'section': sections[sec_key],
                    'title': title,
                    'description': f"{title} bo'yicha universitet o'quv moduli.",
                    'status': ContentStatus.PUBLISHED,
                    'order': order,
                },
            )
            courses[slug] = obj
        return sections, courses

    def _seed_books_chapters_materials(self, langs, sections, courses):
        book_specs = [
            {
                'slug': 'think-python-3e',
                'title': 'Think Python (3-nashr)',
                'author': 'Allen B. Downey',
                'license_name': 'CC BY-NC-SA 4.0',
                'source_url': 'https://greenteapress.com/wp/think-python/',
                'section': sections['python'],
                'language': langs['python'],
                'course': courses['python-backend-course'],
                'badge_label': 'Asosiy darslik',
                'order': 1,
                'description': (
                    "Allen B. Downey qalamiga mansub dunyoga mashhur ochiq litsenziyali Python darsligi. "
                    "O'zgaruvchilar, funksiyalar, rekursiya va ma'lumot tuzilmalarini dasturchi kabi fikrlash orqali o'rgatadi."
                ),
                'chapters': [
                    (1, 'dasturlash-va-ozgaruvchilar', "Dasturlash yo'li: O'zgaruvchilar va ifodalar",
                     "## Dasturchi kabi fikrlash\n\n"
                     "**Think Python** darsligi dasturlashni shunchaki sintaksis sifatida emas, muammoni bo'laklarga ajratib hal qilish san'ati sifatida tushuntiradi.\n\n"
                     "### O'zgaruvchilar va tiplar\n"
                     "Python'da har bir qiymat o'z turiga (`int`, `float`, `str`, `bool`) ega:\n\n"
                     "```python\n"
                     "ism = 'KodMakon'\n"
                     "yil = 2026\n"
                     "pi = 3.14159\n"
                     "print(f'{ism} — {yil}')\n"
                     "```\n\n"
                     "### Arifmetik amallar\n"
                     "- `+`, `-`, `*` — oddiy arifmetik amallar\n"
                     "- `//` — butun bo'lish (`10 // 3 == 3`)\n"
                     "- `%` — qoldiq olish (`10 % 3 == 1`)\n"
                     "- `**` — darajaga ko'tarish (`2 ** 8 == 256`)",
                     "`int`, `float`, `str`, `//`, `%`, `**` operatorlari va `type()` funksiyasi.",
                     "Ikki sonning yig'indisini hisoblaydigan `solve(a, b)` funksiyasini laboratoriyada sinab ko'ring."),
                    (2, 'funksiyalar-va-qaytarma-qiymat', "Funksiyalar, parametrlar va return",
                     "## Funksiyalar nega kerak?\n\n"
                     "Funksiya kodni qayta ishlatish, xatolarni kamaytirish va dasturni o'qishli qilish imkonini beradi.\n\n"
                     "```python\n"
                     "def kvadrat(x):\n"
                     "    return x * x\n\n"
                     "print(kvadrat(7))  # 49\n"
                     "```\n\n"
                     "### Muhim farq: `print()` vs `return`\n"
                     "`print()` faqat ekranga chiqaradi, `return` esa qiymatni chaqiruvchi kodga qaytaradi. "
                     "Test tizimlari va haqiqiy loyihalarda funksiyalar qiymatni **`return`** orqali qaytarishi shart.",
                     "`def` kalit so'zi, parametrlar va `return` qiymati.",
                     "Berilgan satr palindrom ekanini aniqlaydigan `is_palindrome(s)` funksiyasini yozing."),
                    (3, 'shartlar-va-sikllar', "Shart operatorlari, sikllar va rekursiya",
                     "## Mantiqiy tarmoqlanish va takrorlash\n\n"
                     "Algoritmlarning yuragi — `if / elif / else` shartlari hamda `for` va `while` sikllaridir.\n\n"
                     "```python\n"
                     "def fib(n):\n"
                     "    a, b = 0, 1\n"
                     "    for _ in range(n):\n"
                     "        a, b = b, a + b\n"
                     "    return a\n"
                     "```\n\n"
                     "Iterativ yechim rekursiv yechimga nisbatan katta `n` qiymatlarida ancha tez (`O(n)`) ishlaydi.",
                     "`if/elif/else`, `for`, `while` va murakkablik `O(n)`.",
                     "Fibonachchi ketma-ketligining n-hadini topuvchi laboratoriya mashqini bajaring."),
                ],
                'materials': [
                    ('python-algoritmik-xarita', "Python Sintaksis va Algoritmlar Xaritasi (Interaktiv)", MaterialType.HTML,
                     "<div style='font-family:sans-serif;color:#e2e8f0;background:#0f172a;padding:20px;border-radius:10px;'>"
                     "<h2 style='color:#f59e0b;'>Think Python — Tezkor Eslatma</h2>"
                     "<ul><li><b>Tiplar:</b> int, float, str, list, tuple, dict, set</li>"
                     "<li><b>Funksiya:</b> <code>def nomi(a, b): return a + b</code></li>"
                     "<li><b>Sikl:</b> <code>for x in range(10): ...</code></li>"
                     "<li><b>Manba:</b> Allen B. Downey — Think Python (CC BY-NC-SA 4.0)</li></ul></div>"),
                ],
            },
            {
                'slug': 'a-byte-of-python',
                'title': 'A Byte of Python',
                'author': 'Swaroop C H',
                'license_name': 'CC BY-SA 4.0',
                'source_url': 'https://python.swaroopch.com/',
                'section': sections['python'],
                'language': langs['python'],
                'course': courses['python-backend-course'],
                'badge_label': 'Yangi boshlovchilar',
                'order': 2,
                'description': (
                    "Swaroop C H tomonidan yozilgan eng mashhur bepul Python qo'llanmasi. "
                    "Ma'lumot tuzilmalari (list, dict, tuple, set) va OOP tamoyillarini sodda misollar bilan yoritadi."
                ),
                'chapters': [
                    (1, 'malumot-tuzilmalari-list-dict', "Ma'lumot tuzilmalari: List, Tuple, Dict va Set",
                     "## Python'ning 4 asosiy tuzilmasi\n\n"
                     "1. **`list`** — tartiblangan, o'zgaruvchan ro'yxat: `[1, 2, 3]`\n"
                     "2. **`tuple`** — o'zgarmas (immutable) kortej: `(10, 20)`\n"
                     "3. **`dict`** — kalit-qiymat lug'at: `{'til': 'Python', 'yil': 1991}`\n"
                     "4. **`set`** — takrorlanmas to'plam: `{1, 2, 3}`\n\n"
                     "```python\n"
                     "talaba = {'ism': 'Madina', 'ball': 95}\n"
                     "print(talaba.get('ball', 0))\n"
                     "```",
                     "`list`, `tuple`, `dict`, `set` farqlari va qidirish tezligi (`O(1)` vs `O(n)`).",
                     "Lug'at va ro'yxatlar bo'yicha uy vazifasi testini topshiring."),
                    (2, 'python-oop-asoslari', "Obyektga yo'naltirilgan dasturlash (Class va Object)",
                     "## Sinflar va Obyektlar\n\n"
                     "```python\n"
                     "class Talaba:\n"
                     "    def __init__(self, ism, kurs):\n"
                     "        self.ism = ism\n"
                     "        self.kurs = kurs\n\n"
                     "    def tanishtir(self):\n"
                     "        return f'{self.ism} ({self.kurs}-kurs)'\n"
                     "```",
                     "`class`, `__init__`, `self` va metodlar.",
                     "O'zingizning `Kitob` sinfingizni loyihalang."),
                ],
                'materials': [
                    ('byte-of-python-cheatsheet', "Python Ma'lumot Tuzilmalari Konspekti", MaterialType.TEXT,
                     "### Qaysi tuzilmani qachon tanlash kerak?\n\n"
                     "- Tartib muhim va element qo'shish/o'chirish kerak -> **`list`**\n"
                     "- O'zgarmas koordinata yoki kalit -> **`tuple`**\n"
                     "- Kalit orqali tezkor qidiruv (`O(1)`) -> **`dict`**\n"
                     "- Dublikatlarni olib tashlash -> **`set`**\n\n"
                     "*Manba: A Byte of Python (Swaroop C H, CC BY-SA 4.0)*"),
                ],
            },
            {
                'slug': 'eloquent-javascript-4e',
                'title': 'Eloquent JavaScript (4-nashr)',
                'author': 'Marijn Haverbeke',
                'license_name': 'CC BY-NC 3.0',
                'source_url': 'https://eloquentjavascript.net/',
                'section': sections['javascript'],
                'language': langs['javascript'],
                'course': courses['js-web-course'],
                'badge_label': 'Web & Node.js',
                'order': 3,
                'description': (
                    "Marijn Haverbeke tomonidan yozilgan zamonaviy JavaScript darsligi. "
                    "Qiymatlar, funksiyalar, massiv metodlari, asinxron dasturlash va Node.js ni chuqur o'rgatadi."
                ),
                'chapters': [
                    (1, 'js-qiymatlar-va-operatorlar', "Qiymatlar, turlar va operatorlar (ES6+)",
                     "## Zamonaviy JavaScript asoslari\n\n"
                     "JavaScript'da o'zgaruvchilar uchun `let` va `const` ishlatiladi (`var` o'rniga).\n\n"
                     "```javascript\n"
                     "const platforma = 'KodMakon';\n"
                     "let ball = 100;\n"
                     "console.log(`${platforma}: ${ball} XP`);\n"
                     "```\n\n"
                     "Har doim qat'iy tenglik (`===` va `!==`) operatoridan foydalaning.",
                     "`let`, `const`, shablon satrlar (template literals) va `===`.",
                     "Node.js laboratoriyasida ikki son yig'indisini hisoblang."),
                    (2, 'js-funksiyalar-va-massivlar', "Arrow funksiyalar, Massivlar (map, filter, reduce)",
                     "## Yuqori tartibli funksiyalar\n\n"
                     "Eloquent JavaScript'da funksional yondashuv asosiy o'rinda turadi:\n\n"
                     "```javascript\n"
                     "const sonlar = [4, 12, 7, 25, 3];\n"
                     "const engKatta = Math.max(...sonlar);\n"
                     "const yigindi = sonlar.reduce((acc, x) => acc + x, 0);\n"
                     "console.log(engKatta, yigindi);\n"
                     "```",
                     "Arrow function `=>`, spread `...`, `map`, `filter`, `reduce`.",
                     "Massivdagi eng katta sonni topuvchi JS laboratoriyasini yeching."),
                    (3, 'js-asinxron-dasturlash', "Promise va async/await asoslari",
                     "## Asinxron kod yozish\n\n"
                     "```javascript\n"
                     "async function yukla() {\n"
                     "  return 'Tayyor!';\n"
                     "}\n"
                     "```",
                     "`Promise`, `async`, `await` va `try/catch`.",
                     "JavaScript yakuniy sinov testini topshiring."),
                ],
                'materials': [
                    ('js-es6-qollanma', "JavaScript ES6+ va Node.js STDIN Qo'llanmasi", MaterialType.HTML,
                     "<div style='font-family:sans-serif;color:#e2e8f0;background:#0f172a;padding:20px;border-radius:10px;'>"
                     "<h2 style='color:#38bdf8;'>Node.js Laboratoriya Qo'llanmasi</h2>"
                     "<p>Laboratoriyada kirish ma'lumotini o'qishning 2 xil usuli:</p>"
                     "<pre style='background:#020617;padding:12px;border-radius:8px;color:#fbbf24;'>"
                     "const data = STDIN.split(/\\s+/).map(Number);\n"
                     "// yoki standart Node.js usuli:\n"
                     "const raw = require('fs').readFileSync(0, 'utf8').trim();</pre>"
                     "<p style='font-size:12px;color:#94a3b8;'>Manba: Eloquent JavaScript (Marijn Haverbeke, CC BY-NC 3.0)</p></div>"),
                ],
            },
            {
                'slug': 'database-design-2e',
                'title': 'Database Design (2-nashr)',
                'author': 'Adrienne Watt, Nelson Eng (BCcampus)',
                'license_name': 'CC BY 4.0',
                'source_url': 'https://opentextbc.ca/dbdesign01/',
                'section': sections['sql'],
                'language': langs['sql'],
                'course': courses['python-backend-course'],
                'badge_label': 'SQL & Baza',
                'order': 4,
                'description': (
                    "BCcampus Open Education ochiq darsligi. Relatsion ma'lumotlar bazasini loyihalash, "
                    "normallashtirish, ER-diagrammalar va SQL so'rov tilini amaliy misollar bilan o'rgatadi."
                ),
                'chapters': [
                    (1, 'relatsion-model-va-select', "Relatsion model va SQL SELECT asoslari",
                     "## Jadvallar, kalitlar va SELECT\n\n"
                     "Relatsion bazada ma'lumotlar qatorlar (tuple) va ustunlar (attribute) ko'rinishida saqlanadi.\n\n"
                     "```sql\n"
                     "SELECT first_name, last_name\n"
                     "FROM students\n"
                     "WHERE city = 'Tashkent'\n"
                     "ORDER BY first_name;\n"
                     "```",
                     "Primary Key, Foreign Key, `SELECT`, `WHERE`, `ORDER BY`.",
                     "SQL laboratoriyasida Toshkentlik talabalar ro'yxatini chiqaring."),
                    (2, 'sql-join-va-agregatsiya', "JOIN birlashtirishlar va GROUP BY agregatsiyasi",
                     "## Bir nechta jadvallarni bog'lash\n\n"
                     "```sql\n"
                     "SELECT c.title, COUNT(e.student_id) AS talabalar, ROUND(AVG(e.grade), 1) AS ortacha\n"
                     "FROM courses c\n"
                     "JOIN enrollments e ON c.course_id = e.course_id\n"
                     "GROUP BY c.title;\n"
                     "```",
                     "`INNER JOIN`, `LEFT JOIN`, `COUNT`, `AVG`, `GROUP BY`, `HAVING`.",
                     "Kurslar bo'yicha o'rtacha bahoni hisoblovchi SQL laboratoriyasini ishlang."),
                    (3, 'normallashtirish-1nf-3nf', "Ma'lumotlar bazasini normallashtirish (1NF, 2NF, 3NF)",
                     "## Ortiqcha takrorlanishni yo'qotish\n\n"
                     "- **1NF:** Har bir katakda bitta atomar qiymat bo'lishi.\n"
                     "- **2NF:** Asosiy kalitning bir qismiga bog'liqlikni yo'qotish.\n"
                     "- **3NF:** Tranzitiv bog'liqliklarni alohida jadvallarga ajratish.",
                     "1NF, 2NF, 3NF normal shakllari.",
                     "SQL asoslari testini va JOIN amaliyot vazifasini topshiring."),
                ],
                'materials': [
                    ('sql-school-db-sxema', "Amaliy Baza (school.db) Jadvallar Sxemasi", MaterialType.TEXT,
                     "### Laboratoriyadagi `school.db` tuzilmasi\n\n"
                     "- **`students`** (`student_id, first_name, last_name, gender, city, birth_date, enrolled_date`)\n"
                     "- **`teachers`** (`teacher_id, full_name, subject, hired_date, salary`)\n"
                     "- **`courses`** (`course_id, title, category, credits, price`)\n"
                     "- **`enrollments`** (`enrollment_id, student_id, course_id, teacher_id, enrolled_at, grade, status`)\n\n"
                     "*Manba: Database Design 2nd Edition (Adrienne Watt & Nelson Eng, CC BY 4.0)*"),
                ],
            },
            {
                'slug': 'think-cpp',
                'title': 'Think C++ (How to Think Like a Computer Scientist)',
                'author': 'Allen B. Downey',
                'license_name': 'GNU FDL',
                'source_url': 'https://greenteapress.com/wp/think-cpcpp/',
                'section': sections['cpp'],
                'language': langs['cpp'],
                'course': courses['systems-engineering-course'],
                'badge_label': 'Tizimli til',
                'order': 5,
                'description': (
                    "Allen B. Downey ning ochiq C++ darsligi. Statik tiplar, standart kiritish-chiqarish (`iostream`), "
                    "funksiyalar, massivlar va strukturalarni bosqichma-bosqich tushuntiradi."
                ),
                'chapters': [
                    (1, 'cpp-kirish-va-iostream', "C++ dasturi tuzilmasi va cin/cout",
                     "## Birinchi C++ dasturi\n\n"
                     "```cpp\n"
                     "#include <iostream>\n"
                     "using namespace std;\n\n"
                     "int main() {\n"
                     "    int a, b;\n"
                     "    cin >> a >> b;\n"
                     "    cout << a + b << endl;\n"
                     "    return 0;\n"
                     "}\n"
                     "```",
                     "`#include <iostream>`, `int main()`, `cin`, `cout`, `return 0;`.",
                     "C++ laboratoriyasida ikki son yig'indisini yozing."),
                    (2, 'cpp-funksiyalar-va-ozgaruvchilar', "Qiymatlarni almashtirish, funksiyalar va xotira",
                     "## O'zgaruvchilar va `swap`\n\n"
                     "C++ da qiymatlarni almashtirish uchun vaqtinchalik `temp` o'zgaruvchisi yoki `std::swap(a, b)` ishlatiladi.\n\n"
                     "```cpp\n"
                     "int temp = a;\n"
                     "a = b;\n"
                     "b = temp;\n"
                     "```",
                     "Statik tiplar (`int`, `double`, `string`), `temp` va `swap`.",
                     "Qiymatlarni almashtirish laboratoriyasini bajaring."),
                ],
                'materials': [],
            },
            {
                'slug': 'think-java-2e',
                'title': 'Think Java (2-nashr)',
                'author': 'Allen B. Downey, Chris Mayfield',
                'license_name': 'CC BY-NC-SA 4.0',
                'source_url': 'https://greenteapress.com/wp/think-java/',
                'section': sections['java'],
                'language': langs['java'],
                'course': courses['systems-engineering-course'],
                'badge_label': 'OOP & Enterprise',
                'order': 6,
                'description': (
                    "Allen B. Downey va Chris Mayfield ning ochiq Java darsligi. "
                    "JVM, sinflar, metodlar, Scanner kiritish va obyektga yo'naltirilgan dasturlash asoslari."
                ),
                'chapters': [
                    (1, 'java-sinflar-va-main', "Java sinflari va main metodi",
                     "## Java dasturining asosiy strukturasi\n\n"
                     "```java\n"
                     "public class Solution {\n"
                     "    public static void main(String[] args) {\n"
                     "        System.out.println(\"Salom Java!\");\n"
                     "    }\n"
                     "}\n"
                     "```",
                     "`public class`, `public static void main`, `System.out.println`.",
                     "Java laboratoriyasida ilk dasturingizni ishga tushiring."),
                    (2, 'java-scanner-va-metodlar', "Scanner bilan kiritish va statik metodlar",
                     "## Foydalanuvchidan ma'lumot olish\n\n"
                     "```java\n"
                     "import java.util.Scanner;\n"
                     "public class Solution {\n"
                     "    public static void main(String[] args) {\n"
                     "        Scanner sc = new Scanner(System.in);\n"
                     "        int a = sc.nextInt();\n"
                     "        int b = sc.nextInt();\n"
                     "        System.out.println(a + b);\n"
                     "    }\n"
                     "}\n"
                     "```",
                     "`java.util.Scanner`, `nextInt()`, metod e'lonlari.",
                     "Java ikki son yig'indisi va ko'paytmasi mashqlarini ishlang."),
                ],
                'materials': [],
            },
            {
                'slug': 'intro-to-programming-in-go',
                'title': 'An Introduction to Programming in Go',
                'author': 'Caleb Doxsey',
                'license_name': 'CC BY 3.0',
                'source_url': 'https://www.golang-book.com/',
                'section': sections['go-lang'],
                'language': langs['go'],
                'course': courses['systems-engineering-course'],
                'badge_label': 'Cloud & Backend',
                'order': 7,
                'description': (
                    "Caleb Doxsey tomonidan yozilgan ochiq Go (Golang) darsligi. "
                    "Paketlar, tiplar, slice/map, funksiyalar va goroutine asoslarini sodda tushuntiradi."
                ),
                'chapters': [
                    (1, 'go-paketlar-va-fmt', "Go dasturi tuzilmasi: package main va fmt",
                     "## Go'da dastur boshlash\n\n"
                     "```go\n"
                     "package main\n\n"
                     "import \"fmt\"\n\n"
                     "func main() {\n"
                     "    fmt.Println(\"Salom Go!\")\n"
                     "}\n"
                     "```",
                     "`package main`, `import \"fmt\"`, `func main()`.",
                     "Go: Hello World laboratoriyasini bajaring."),
                    (2, 'go-ozgaruvchilar-va-funksiyalar', "O'zgaruvchilar, fmt.Scan va funksiyalar",
                     "## Kiritish va funksiya e'loni\n\n"
                     "```go\n"
                     "package main\n\n"
                     "import \"fmt\"\n\n"
                     "func main() {\n"
                     "    var a, b int\n"
                     "    fmt.Scan(&a, &b)\n"
                     "    fmt.Println(a + b)\n"
                     "}\n"
                     "```",
                     "`var`, `:=`, `fmt.Scan`, `func` qaytish tiplari.",
                     "Go ikki son yig'indisi va ko'paytmasi laboratoriyalarini yeching."),
                ],
                'materials': [],
            },
        ]

        books = {}
        materials = {}
        for spec in book_specs:
            book, _ = Book.objects.update_or_create(
                slug=spec['slug'],
                defaults={
                    'section': spec['section'],
                    'language': spec['language'],
                    'course': spec['course'],
                    'title': spec['title'],
                    'author': spec['author'],
                    'license_name': spec['license_name'],
                    'source_url': spec['source_url'],
                    'description': spec['description'],
                    'badge_label': spec['badge_label'],
                    'is_public_free': True,
                    'status': ContentStatus.PUBLISHED,
                    'order': spec['order'],
                },
            )
            books[spec['slug']] = book

            for ch_num, ch_slug, ch_title, ch_content, ch_summary, ch_work in spec['chapters']:
                Chapter.objects.update_or_create(
                    book=book,
                    slug=ch_slug,
                    defaults={
                        'title': ch_title,
                        'chapter_number': ch_num,
                        'order': ch_num,
                        'word_count': len(ch_content.split()),
                        'content': ch_content,
                        'summary': ch_summary,
                        'student_work': ch_work,
                        'is_free_preview': True,
                        'status': ContentStatus.PUBLISHED,
                    },
                )

            for m_idx, (m_slug, m_title, m_type, m_text) in enumerate(spec['materials'], start=1):
                mat, _ = Material.objects.update_or_create(
                    book=book,
                    slug=m_slug,
                    defaults={
                        'title': m_title,
                        'material_type': m_type,
                        'text_content': m_text,
                        'order': m_idx,
                        'status': ContentStatus.PUBLISHED,
                    },
                )
                materials[m_slug] = mat

        return books, materials

    def _seed_labs(self, langs, sections, books):
        sql_schema = (
            "students(student_id, first_name, last_name, gender, city, birth_date, enrolled_date)\n"
            "teachers(teacher_id, full_name, subject, hired_date, salary)\n"
            "courses(course_id, title, category, credits, price)\n"
            "enrollments(enrollment_id, student_id, course_id, teacher_id, enrolled_at, grade, status)"
        )

        lab_specs = [
            # --- PYTHON (3 ta: Oson, O'rta, Qiyin) ---
            {
                'slug': 'py-sum-two',
                'title': "Python: Ikki son yig'indisi (Funksiya)",
                'language': langs['python'],
                'section': sections['python'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 1,
                'description': "Ikki butun son `a` va `b` ni qabul qilib, ularning yig'indisini qaytaruvchi `solve(a, b)` funksiyasini yozing.",
                'starter_code': "def solve(a, b):\n    # Yig'indini qaytaring\n    pass\n",
                'sample_solution': "def solve(a, b):\n    return a + b\n",
                'required_function_name': 'solve',
                'hint_1': "Funksiya natijani `print()` bilan emas, `return a + b` orqali qaytarishi kerak.",
                'tests': [
                    ('3 7', '10', False),
                    ('-5 12', '7', False),
                    ('125 375', '500', True),
                ],
            },
            {
                'slug': 'py-palindrome',
                'title': "Python: Palindrom satr tekshiruvi",
                'language': langs['python'],
                'section': sections['python'],
                'book': books['think-python-3e'],  # Kitobga biriktirilgan (4-ISH qulf namunasi)
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 2,
                'description': "Berilgan `s` satri palindrom (chapdan ham, o'ngdan ham bir xil o'qilishi, katta-kichik harflarni farqlamasdan) bo'lsa `True`, aks holda `False` qaytaruvchi `is_palindrome(s)` funksiyasini yozing.",
                'starter_code': "def is_palindrome(s):\n    pass\n",
                'sample_solution': "def is_palindrome(s):\n    clean = s.lower().replace(' ', '')\n    return clean == clean[::-1]\n",
                'required_function_name': 'is_palindrome',
                'hint_1': "Satrni kichik harfga o'tkazib (`s.lower()`), teskarisi (`[::-1]`) bilan solishtiring.",
                'tests': [
                    ('Aziza', 'True', False),
                    ('Python', 'False', False),
                    ('Non', 'True', True),
                ],
            },
            {
                'slug': 'py-fibonacci-nth',
                'title': "Python: Fibonachchi N-hadini hisoblash",
                'language': langs['python'],
                'section': sections['python'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 40,
                'order': 3,
                'description': "Fibonachchi ketma-ketligining n-hadini (`fib(0)=0, fib(1)=1, fib(6)=8`) qaytaruvchi `fib(n)` funksiyasini yozing.",
                'starter_code': "def fib(n):\n    pass\n",
                'sample_solution': "def fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
                'required_function_name': 'fib',
                'hint_1': "Sikl yordamida `a, b = b, a + b` almashishidan foydalaning.",
                'tests': [
                    ('6', '8', False),
                    ('10', '55', False),
                    ('15', '610', True),
                ],
            },

            # --- JAVASCRIPT / NODE.JS (3 ta: Oson, O'rta, Qiyin — HAQIQIY NODE.JS SANDBOX) ---
            {
                'slug': 'js-sum-two',
                'title': "JS: Ikki son yig'indisi (Node.js)",
                'language': langs['javascript'],
                'section': sections['javascript'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 4,
                'description': "Kirish (`STDIN`) orqali bo'shliq bilan ajratilgan ikki son beriladi. Ularning yig'indisini `console.log()` orqali chiqaring.",
                'starter_code': "const [a, b] = STDIN.split(/\\s+/).map(Number);\nconsole.log(a + b);\n",
                'sample_solution': "const [a, b] = STDIN.split(/\\s+/).map(Number);\nconsole.log(a + b);\n",
                'hint_1': "`STDIN.split(/\\s+/).map(Number)` orqali sonlar massivini oling.",
                'tests': [
                    ('4 9', '13', False),
                    ('100 250', '350', False),
                    ('-10 45', '35', True),
                ],
            },
            {
                'slug': 'js-array-max',
                'title': "JS: Massivdagi eng katta son (Node.js)",
                'language': langs['javascript'],
                'section': sections['javascript'],
                'book': books['eloquent-javascript-4e'],  # Kitobga biriktirilgan
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 5,
                'description': "Kirish (`STDIN`) orqali bir qatorda sonlar ro'yxati beriladi. Ularning ichidan eng kattasini topib `console.log()` bilan chiqaring.",
                'starter_code': "const nums = STDIN.split(/\\s+/).map(Number);\n// Eng katta elementni chiqaring\n",
                'sample_solution': "const nums = STDIN.split(/\\s+/).map(Number);\nconsole.log(Math.max(...nums));\n",
                'hint_1': "`Math.max(...nums)` yoki `reduce` dan foydalaning.",
                'tests': [
                    ('5 12 3 99 42', '99', False),
                    ('-8 -2 -15', '-2', False),
                    ('10 20 30 25 15', '30', True),
                ],
            },
            {
                'slug': 'js-word-count',
                'title': "JS: Unikal so'zlar sonini hisoblash",
                'language': langs['javascript'],
                'section': sections['javascript'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 40,
                'order': 6,
                'description': "Kirish (`STDIN`) orqali matn beriladi. Undagi takrorlanmas (unikal, kichik harfga o'tkazilgan) so'zlar sonini chiqaring.",
                'starter_code': "const words = STDIN.toLowerCase().split(/\\s+/).filter(Boolean);\n",
                'sample_solution': "const words = STDIN.toLowerCase().split(/\\s+/).filter(Boolean);\nconsole.log(new Set(words).size);\n",
                'hint_1': "`new Set(words).size` takrorlanmas elementlar sonini beradi.",
                'tests': [
                    ('salom dunyo salom js', '3', False),
                    ('Code code CODE', '1', False),
                    ('bir ikki uch ikki tort', '4', True),
                ],
            },

            # --- SQL (3 ta: Oson, O'rta, Qiyin — HAQIQIY SQLITE SANDBOX) ---
            {
                'slug': 'sql-tashkent-students',
                'title': "SQL: Toshkentlik talabalar ro'yxati",
                'language': langs['sql'],
                'section': sections['sql'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 7,
                'description': "`students` jadvalidan `city = 'Tashkent'` bo'lgan talabalarning `first_name` va `last_name` ustunlarini `first_name` bo'yicha alifbo tartibida chiqaring.",
                'starter_code': "SELECT first_name, last_name\nFROM students\nWHERE city = 'Tashkent'\nORDER BY first_name;",
                'sample_solution': "SELECT first_name, last_name FROM students WHERE city = 'Tashkent' ORDER BY first_name;",
                'sql_schema_info': sql_schema,
                'sql_check_order': False,
                'hint_1': "`WHERE city = 'Tashkent'` shartidan foydalaning.",
                'tests': [
                    ('', "Aziza Karimova\nAziza Saidova\nMadina Rahimova\nRustam Toshev\nZulfiya Karimova", False),
                ],
            },
            {
                'slug': 'sql-course-counts',
                'title': "SQL: Har bir kursdagi talabalar soni (JOIN + GROUP BY)",
                'language': langs['sql'],
                'section': sections['sql'],
                'book': books['database-design-2e'],
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 8,
                'description': "`courses` va `enrollments` jadvallarini bog'lab, har bir kursning nomi (`title`) va unga yozilgan talabalar sonini (`COUNT(*)`) chiqaring.",
                'starter_code': "SELECT c.title, COUNT(e.enrollment_id)\nFROM courses c\nJOIN enrollments e ON c.course_id = e.course_id\nGROUP BY c.title;",
                'sample_solution': "SELECT c.title, COUNT(e.enrollment_id) FROM courses c JOIN enrollments e ON c.course_id = e.course_id GROUP BY c.title;",
                'sql_schema_info': sql_schema,
                'sql_check_order': False,
                'hint_1': "`JOIN enrollments e ON c.course_id = e.course_id` va `GROUP BY c.title` ishlating.",
                'tests': [
                    ('', "Python Asoslari 3\nSQL va Ma'lumotlar Bazasi 5", False),
                ],
            },
            {
                'slug': 'sql-top-grades',
                'title': "SQL: 90 dan yuqori baho olgan a'lochi talabalar",
                'language': langs['sql'],
                'section': sections['sql'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 40,
                'order': 9,
                'description': "`students` va `enrollments` jadvallaridan bahosi `grade > 90` bo'lgan talabalarning `first_name` va `grade` ustunlarini baho kamayish tartibida (`ORDER BY grade DESC`) chiqaring.",
                'starter_code': "SELECT s.first_name, e.grade\nFROM students s\nJOIN enrollments e ON s.student_id = e.student_id\nWHERE e.grade > 90\nORDER BY e.grade DESC;",
                'sample_solution': "SELECT s.first_name, e.grade FROM students s JOIN enrollments e ON s.student_id = e.student_id WHERE e.grade > 90 ORDER BY e.grade DESC;",
                'sql_schema_info': sql_schema,
                'sql_check_order': True,
                'hint_1': "`WHERE e.grade > 90 ORDER BY e.grade DESC` qoidasini qo'llang.",
                'tests': [
                    ('', "Rustam 95\nMadina 92\nZulfiya 91", False),
                ],
            },

            # --- C++ (3 ta: Oson, O'rta, Qiyin) ---
            {
                'slug': 'cpp-sum-two',
                'title': "C++: Ikki son yig'indisi",
                'language': langs['cpp'],
                'section': sections['cpp'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 10,
                'description': "`cin` orqali ikki butun son `a` va `b` beriladi. Ularning yig'indisini `cout` orqali chiqaring.",
                'starter_code': "#include <iostream>\nusing namespace std;\n\nint main() {\n    int a, b;\n    cin >> a >> b;\n    cout << a + b;\n    return 0;\n}\n",
                'sample_solution': "#include <iostream>\nusing namespace std;\nint main() {\n    int a, b;\n    cin >> a >> b;\n    cout << a + b;\n    return 0;\n}\n",
                'hint_1': "`cin >> a >> b; cout << a + b;` yozing.",
                'tests': [
                    ('7 8', '15', False),
                    ('40 60', '100', True),
                ],
            },
            {
                'slug': 'cpp-swap-values',
                'title': "C++: Ikki qiymatni almashtirish (Swap)",
                'language': langs['cpp'],
                'section': sections['cpp'],
                'book': books['think-cpp'],
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 11,
                'description': "Ikki son `a` va `b` beriladi. `temp` yoki `swap` yordamida ularning qiymatini almashtirib chiqaring.",
                'starter_code': "#include <iostream>\nusing namespace std;\n\nint main() {\n    int a, b, temp;\n    cin >> a >> b;\n    temp = a; a = b; b = temp;\n    cout << a << \" \" << b;\n    return 0;\n}\n",
                'sample_solution': "#include <iostream>\nusing namespace std;\nint main() {\n    int a, b, temp;\n    cin >> a >> b;\n    temp = a; a = b; b = temp;\n    cout << a << \" \" << b;\n    return 0;\n}\n",
                'hint_1': "`temp = a; a = b; b = temp;` orqali qiymatlarni almashtiring.",
                'tests': [
                    ('3 9', '9 3', False),
                    ('12 45', '45 12', True),
                ],
            },
            {
                'slug': 'cpp-product-two',
                'title': "C++: To'g'ri to'rtburchak yuzi (a * b)",
                'language': langs['cpp'],
                'section': sections['cpp'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 35,
                'order': 12,
                'description': "To'g'ri to'rtburchakning tomonlari `a` va `b` berilgan. Uning yuzasini (`a * b`) hisoblab chiqaring.",
                'starter_code': "#include <iostream>\nusing namespace std;\n\nint main() {\n    long long a, b;\n    cin >> a >> b;\n    cout << a * b;\n    return 0;\n}\n",
                'sample_solution': "#include <iostream>\nusing namespace std;\nint main() {\n    long long a, b;\n    cin >> a >> b;\n    cout << a * b;\n    return 0;\n}\n",
                'hint_1': "`a * b` ko'paytmasini chiqaring.",
                'tests': [
                    ('6 7', '42', False),
                    ('12 10', '120', True),
                ],
            },

            # --- JAVA (3 ta: Oson, O'rta, Qiyin) ---
            {
                'slug': 'java-hello-world',
                'title': "Java: Salom Java chop etish",
                'language': langs['java'],
                'section': sections['java'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 13,
                'description': "`Solution` sinfida `main` metodi orqali ekranga `Salom Java!` satrini chop eting.",
                'starter_code': "public class Solution {\n    public static void main(String[] args) {\n        System.out.println(\"Salom Java!\");\n    }\n}\n",
                'sample_solution': "public class Solution {\n    public static void main(String[] args) {\n        System.out.println(\"Salom Java!\");\n    }\n}\n",
                'hint_1': "`System.out.println(\"Salom Java!\");` yozing.",
                'tests': [
                    ('', 'Salom Java!', False),
                ],
            },
            {
                'slug': 'java-sum-two',
                'title': "Java: Ikki son yig'indisi (Scanner)",
                'language': langs['java'],
                'section': sections['java'],
                'book': books['think-java-2e'],
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 14,
                'description': "`Scanner` yordamida `a` va `b` butun sonlarini o'qib, ularning yig'indisini chop eting.",
                'starter_code': "import java.util.Scanner;\npublic class Solution {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        System.out.println(a + b);\n    }\n}\n",
                'sample_solution': "import java.util.Scanner;\npublic class Solution {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        System.out.println(a + b);\n    }\n}\n",
                'hint_1': "`sc.nextInt()` bilan ikki sonni o'qib `a + b` chiqaring.",
                'tests': [
                    ('11 19', '30', False),
                    ('50 75', '125', True),
                ],
            },
            {
                'slug': 'java-multiply-two',
                'title': "Java: Ikki son ko'paytmasi",
                'language': langs['java'],
                'section': sections['java'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 35,
                'order': 15,
                'description': "`a` va `b` sonlarining ko'paytmasini hisoblovchi Java dasturini yozing.",
                'starter_code': "import java.util.Scanner;\npublic class Solution {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        System.out.println(a * b);\n    }\n}\n",
                'sample_solution': "import java.util.Scanner;\npublic class Solution {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        System.out.println(a * b);\n    }\n}\n",
                'hint_1': "`System.out.println(a * b);` yozing.",
                'tests': [
                    ('8 9', '72', False),
                    ('15 4', '60', True),
                ],
            },

            # --- GO (3 ta: Oson, O'rta, Qiyin) ---
            {
                'slug': 'go-hello-world',
                'title': "Go: Salom Go! chop etish",
                'language': langs['go'],
                'section': sections['go-lang'],
                'book': None,
                'difficulty': LabTask.Difficulty.EASY,
                'xp_reward': 15,
                'order': 16,
                'description': "`package main` va `fmt.Println` yordamida ekranga `Salom Go!` matnini chiqaring.",
                'starter_code': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    fmt.Println(\"Salom Go!\")\n}\n",
                'sample_solution': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    fmt.Println(\"Salom Go!\")\n}\n",
                'hint_1': "`fmt.Println(\"Salom Go!\")` dan foydalaning.",
                'tests': [
                    ('', 'Salom Go!', False),
                ],
            },
            {
                'slug': 'go-sum-two',
                'title': "Go: Ikki son yig'indisi (fmt.Scan)",
                'language': langs['go'],
                'section': sections['go-lang'],
                'book': books['intro-to-programming-in-go'],
                'difficulty': LabTask.Difficulty.MEDIUM,
                'xp_reward': 25,
                'order': 17,
                'description': "`fmt.Scan(&a, &b)` orqali ikki sonni o'qib, yig'indisini `fmt.Println(a + b)` bilan chiqaring.",
                'starter_code': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    var a, b int\n    fmt.Scan(&a, &b)\n    fmt.Println(a + b)\n}\n",
                'sample_solution': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    var a, b int\n    fmt.Scan(&a, &b)\n    fmt.Println(a + b)\n}\n",
                'hint_1': "`fmt.Scan(&a, &b)` va `fmt.Println(a + b)` yozing.",
                'tests': [
                    ('14 16', '30', False),
                    ('25 75', '100', True),
                ],
            },
            {
                'slug': 'go-product-two',
                'title': "Go: Ikki son ko'paytmasi",
                'language': langs['go'],
                'section': sections['go-lang'],
                'book': None,
                'difficulty': LabTask.Difficulty.HARD,
                'xp_reward': 35,
                'order': 18,
                'description': "Ikki son `a` va `b` ni o'qib ularning ko'paytmasini (`a * b`) chiqaruvchi Go dasturini yozing.",
                'starter_code': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    var a, b int\n    fmt.Scan(&a, &b)\n    fmt.Println(a * b)\n}\n",
                'sample_solution': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    var a, b int\n    fmt.Scan(&a, &b)\n    fmt.Println(a * b)\n}\n",
                'hint_1': "`fmt.Println(a * b)` yozing.",
                'tests': [
                    ('9 5', '45', False),
                    ('11 11', '121', True),
                ],
            },
        ]

        skeletons = {
            'python': "# Yechimingizni shu yerga yozing\n",
            'javascript': "// Yechimingizni shu yerga yozing\n",
            'sql': "-- So'rovingizni shu yerga yozing\nSELECT ",
            'cpp': "#include <iostream>\nusing namespace std;\n\nint main() {\n    // Yechimingizni shu yerga yozing\n    return 0;\n}\n",
            'java': "import java.util.Scanner;\n\npublic class Solution {\n    public static void main(String[] args) {\n        // Yechimingizni shu yerga yozing\n    }\n}\n",
            'go': "package main\n\nimport \"fmt\"\n\nfunc main() {\n    // Yechimingizni shu yerga yozing\n    _ = fmt.Println\n}\n",
        }
        labs = {}
        for spec in lab_specs:
            # Boshlang'ich kod hech qachon tayyor yechimning o'zi bo'lmasligi kerak
            if spec['starter_code'].strip() == spec['sample_solution'].strip():
                spec['starter_code'] = skeletons.get(spec['language'].code, '')
            task, _ = LabTask.objects.update_or_create(
                slug=spec['slug'],
                defaults={
                    'title': spec['title'],
                    'language': spec['language'],
                    'section': spec['section'],
                    'book': spec.get('book'),
                    'difficulty': spec['difficulty'],
                    'task_format': LabTask.Format.CODE_WRITING,
                    'xp_reward': spec['xp_reward'],
                    'order': spec['order'],
                    'description': spec['description'],
                    'starter_code': spec['starter_code'],
                    'sample_solution': spec['sample_solution'],
                    'required_function_name': spec.get('required_function_name', ''),
                    'sql_schema_info': spec.get('sql_schema_info', ''),
                    'sql_check_order': spec.get('sql_check_order', False),
                    'hint_1': spec.get('hint_1', ''),
                    'status': ContentStatus.PUBLISHED,
                },
            )
            labs[spec['slug']] = task

            # Test keyslarni dublikatsiz (order bo'yicha) yangilash
            existing_orders = set()
            for idx, (stdin_v, out_v, hidden_v) in enumerate(spec['tests'], start=1):
                existing_orders.add(idx)
                TaskTestCase.objects.update_or_create(
                    task=task,
                    order=idx,
                    defaults={'stdin': stdin_v, 'expected_output': out_v, 'is_hidden': hidden_v},
                )
            task.test_cases.exclude(order__in=existing_orders).delete()

        return labs

    def _seed_assignments(self, langs, sections, courses, books):
        asg_specs = [
            # --- PYTHON (3 ta: Oson Quiz, O'rta Kodli, Qiyin Sinov) ---
            {
                'slug': 'py-basics-quiz',
                'title': "[Oson] Python asoslari va ma'lumot turlari — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['python'],
                'section': sections['python'],
                'course': courses['python-backend-course'],
                'book': None,
                'xp_reward': 50,
                'order': 1,
                'description': "Think Python darsligi 1-2-boblari yuzasidan asosiy operatorlar, o'zgaruvchilar va funksiyalar bo'yicha boshlang'ich test.",
                'questions': [
                    ("Python'da `17 // 5` ifodasi qanday natija qaytaradi?", "3.4", "3", "2", "4", "B", "`//` butun qismni oluvchi bo'lish operatoridir."),
                    ("Funksiya chaqiruvchi kodga qiymat qaytarishi uchun qaysi operator ishlatiladi?", "print", "output", "return", "echo", "C", "`return` funksiyadan qiymat qaytaradi."),
                    ("Qaysi ma'lumot turi o'zgarmas (immutable) hisoblanadi?", "list", "dict", "set", "tuple", "D", "`tuple` yaratilgandan keyin o'zgartirilmaydi."),
                ],
            },
            {
                'slug': 'py-even-sum-code',
                'title': "[O'rta] Python: 1 dan N gacha juft sonlar yig'indisi (Kod)",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.CODE,
                'language': langs['python'],
                'section': sections['python'],
                'course': courses['python-backend-course'],
                'book': None,
                'xp_reward': 75,
                'order': 2,
                'description': "1 dan `n` gacha (n ni ham qo'shib) barcha juft sonlar yig'indisini qaytaruvchi `even_sum(n)` funksiyasini yozing.",
                'sample_input': "10",
                'sample_output': "30",
                'expected_output': "30",
                'required_function_name': "even_sum",
                'hidden_tests': [("7", "12"), ("100", "2550")],
                'reference_solution': "def even_sum(n):\n    return sum(i for i in range(2, n + 1, 2))\n",
            },
            {
                'slug': 'py-backend-final-exam',
                'title': "[Qiyin] Python Backend va SQL — Yakuniy Nazorat Sinovi",
                'assignment_type': AssignmentType.ASSESSMENT,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['python'],
                'section': sections['python'],
                'course': courses['python-backend-course'],
                'book': None,
                'xp_reward': 150,
                'order': 3,
                'description': "Python Backend va Ma'lumotlar Muhandisi o'quv yo'lining yakuniy nazorat imtihoni.",
                'questions': [
                    ("Python `dict` ichidan kalit bo'yicha qidirishning o'rtacha vaqt murakkabligi qancha?", "O(1)", "O(n)", "O(n log n)", "O(n^2)", "A", "Lug'at (hash table) o'rtacha O(1) vaqtda qidiradi."),
                    ("SQL'da agregatsiya qilingan guruhlarni filtrlash uchun qaysi kalit so'z ishlatiladi?", "WHERE", "HAVING", "ORDER BY", "DISTINCT", "B", "`HAVING` `GROUP BY` natijasini filtrlaydi."),
                    ("Iterativ Fibonachchi algoritmining vaqt murakkabligi qanday?", "O(2^n)", "O(n^2)", "O(n)", "O(1)", "C", "Bitta sikl `n` marta aylanadi — O(n)."),
                    ("Django ORM'da N+1 muammosini kamaytirish uchun ForeignKey ga nima ishlatiladi?", "select_related()", "delete()", "raw()", "count()", "A", "`select_related()` SQL JOIN orqali bog'liq ob'ektlarni bitta so'rovda oladi."),
                ],
            },

            # --- JAVASCRIPT (3 ta: Oson Quiz, O'rta Kodli, Qiyin Sinov) ---
            {
                'slug': 'js-basics-quiz',
                'title': "[Oson] JavaScript ES6+ asoslari — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['javascript'],
                'section': sections['javascript'],
                'course': courses['js-web-course'],
                'book': None,
                'xp_reward': 50,
                'order': 4,
                'description': "Eloquent JavaScript 1-2-boblar bo'yicha o'zgaruvchilar, tiplar va qat'iy solishtirish testi.",
                'questions': [
                    ("JavaScript'da qiymat va turni birgalikda tekshiruvchi operator qaysi?", "==", "===", "=", "!=", "B", "`===` ham qiymatni, ham ma'lumot turini tekshiradi."),
                    ("Massivning har bir elementini o'zgartirib yangi massiv qaytaruvchi metod qaysi?", "forEach", "push", "map", "pop", "C", "`Array.prototype.map()` yangi massiv qaytaradi."),
                    ("Qayta qiymat berib bo'lmaydigan (konstanta) o'zgaruvchi qaysi kalit so'z bilan e'lon qilinadi?", "const", "let", "var", "static", "A", "`const` qayta tayinlashga ruxsat bermaydi."),
                ],
            },
            {
                'slug': 'js-array-sum-code',
                'title': "[O'rta] JavaScript: Massiv yig'indisini hisoblash (Node.js Kod)",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.CODE,
                'language': langs['javascript'],
                'section': sections['javascript'],
                'course': courses['js-web-course'],
                'book': None,
                'xp_reward': 75,
                'order': 5,
                'description': "`STDIN` orqali berilgan sonlar yig'indisini `console.log()` orqali chiqaring.",
                'sample_input': "2 4 6 8",
                'sample_output': "20",
                'expected_output': "20",
                'reference_solution': "const sum = STDIN.split(/\\s+/).map(Number).reduce((a, b) => a + b, 0);\nconsole.log(sum);\n",
                'hidden_tests': [("1 1 1", "3"), ("-5 10 100", "105")],
            },
            {
                'slug': 'js-web-final-exam',
                'title': "[Qiyin] JavaScript & Web Dasturlash — Yakuniy Sinov",
                'assignment_type': AssignmentType.ASSESSMENT,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['javascript'],
                'section': sections['javascript'],
                'course': courses['js-web-course'],
                'book': None,
                'xp_reward': 140,
                'order': 6,
                'description': "JavaScript funksional metodlar, Scope, Closure va Promise/async-await bo'yicha yakuniy imtihon.",
                'questions': [
                    ("`async` funksiya har doim nimani qaytaradi?", "String", "Promise", "Array", "Number", "B", "Har qanday `async` funksiya `Promise` qaytaradi."),
                    ("`[1, 2, 3, 4].filter(x => x % 2 === 0)` qanday natija beradi?", "[1, 3]", "[2, 4]", "[2, 4, 6]", "6", "B", "`filter` shartga mos juft sonlarni qoldiradi."),
                    ("`typeof null` JavaScript'da tarixiy sababga ko'ra nima qaytaradi?", "'null'", "'undefined'", "'object'", "'boolean'", "C", "JS da `typeof null === 'object'` — klassik o'ziga xoslik."),
                ],
            },

            # --- SQL (2 ta: Oson Quiz, Qiyin Kodli) ---
            {
                'slug': 'sql-basics-quiz',
                'title': "[Oson] SQL va Relatsion Bazalar — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['sql'],
                'section': sections['sql'],
                'course': courses['python-backend-course'],
                'book': None,
                'xp_reward': 55,
                'order': 7,
                'description': "Database Design (2-nashr) darsligi asosida SELECT, kalitlar va normallashtirish bo'yicha test.",
                'questions': [
                    ("Jadvaldagi har bir yozuvni noyob aniqlovchi ustun nima deyiladi?", "Foreign Key", "Primary Key", "Index", "View", "B", "Primary Key jadvaldagi har bir qatorni yagona qilib belgilaydi."),
                    ("Takrorlanuvchi qiymatlarni olib tashlab chiqarish uchun qaysi kalit so'z ishlatiladi?", "UNIQUE", "DISTINCT", "GROUP", "ONLY", "B", "`SELECT DISTINCT` takrorlanmas qiymatlarni qaytaradi."),
                    ("1-normal shakl (1NF) ning asosiy talabi nima?", "Har bir katakda bitta atomar qiymat bo'lishi", "Jadvalda faqat 1 ta ustun bo'lishi", "JOIN ishlatmaslik", "Indeks qo'shish", "A", "1NF har bir katakda atomar (bo'linmas) qiymat bo'lishini talab qiladi."),
                ],
            },
            {
                'slug': 'sql-teachers-salary-code',
                'title': "[Qiyin] SQL: O'qituvchilar maoshi bo'yicha so'rov (Amaliyot)",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.CODE,
                'language': langs['sql'],
                'section': sections['sql'],
                'course': courses['python-backend-course'],
                'book': None,
                'xp_reward': 85,
                'order': 8,
                'description': "`teachers` jadvalidan maoshi (`salary`) eng yuqori o'qituvchining `full_name` ustunini chiqaruvchi SQL so'rov yozing.",
                'sample_input': "",
                'sample_output': "Sardor Rahmonov",
                'expected_output': "Sardor Rahmonov",
                'reference_solution': "SELECT full_name FROM teachers ORDER BY salary DESC LIMIT 1;",
            },

            # --- C++, JAVA, GO va TIZIMLI IMTIHON (4 ta) ---
            {
                'slug': 'cpp-fundamentals-quiz',
                'title': "[O'rta] C++ tiplar, ko'rsatkichlar va sikllar — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['cpp'],
                'section': sections['cpp'],
                'course': courses['systems-engineering-course'],
                'book': None,
                'xp_reward': 65,
                'order': 9,
                'description': "Think C++ darsligi bo'yicha kompilyatsiya, xotira va standart kutubxona testi.",
                'questions': [
                    ("C++ da standart kiritish-chiqarish (`cin`/`cout`) uchun qaysi sarlavha fayli ulanadi?", "<stdio.h>", "<iostream>", "<string>", "<vector>", "B", "`#include <iostream>` `cin` va `cout` ni taqdim etadi."),
                    ("C++ da o'zgaruvchining xotira manzilini olish uchun qaysi belgi ishlatiladi?", "*", "&", "#", "@", "B", "`&x` o'zgaruvchining xotiradagi manzilini beradi."),
                    ("`int main()` funksiyasi dastur muvaffaqiyatli tugaganini bildirish uchun odatda nima qaytaradi?", "1", "-1", "0", "true", "C", "`return 0;` dastur xatosiz yakunlanganini anglatadi."),
                ],
            },
            {
                'slug': 'java-oop-quiz',
                'title': "[O'rta] Java OOP: Sinflar, merosxo'rlik va interfeyslar — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['java'],
                'section': sections['java'],
                'course': courses['systems-engineering-course'],
                'book': None,
                'xp_reward': 65,
                'order': 10,
                'description': "Think Java darsligi bo'yicha sinflar, konstruktorlar va OOP prinsiplari testi.",
                'questions': [
                    ("Java'da bir sinf boshqa sinfdan meros olishi uchun qaysi kalit so'z ishlatiladi?", "implements", "extends", "inherits", "super", "B", "Sinflar orasida merosxo'rlik `extends` bilan yoziladi."),
                    ("Java kodini baytkodga o'giruvchi kompilyator buyrug'i qaysi?", "java", "javac", "jvm", "jar", "B", "`javac` `.java` faylni `.class` baytkodga kompilyatsiya qiladi."),
                    ("Java'da konsoldan son o'qish uchun odatda qaysi sinf ishlatiladi?", "Reader", "Scanner", "Printer", "Input", "B", "`java.util.Scanner` konsol kiritishini oson o'qiydi."),
                ],
            },
            {
                'slug': 'go-concurrency-quiz',
                'title': "[O'rta] Go (Golang): Slice, Map va Goroutine — Test",
                'assignment_type': AssignmentType.HOMEWORK,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['go'],
                'section': sections['go-lang'],
                'course': courses['systems-engineering-course'],
                'book': None,
                'xp_reward': 65,
                'order': 11,
                'description': "An Introduction to Programming in Go darsligi bo'yicha Go sintaksisi va parallellik testi.",
                'questions': [
                    ("Go'da yangi yengil oqim (goroutine) ishga tushirish uchun qaysi kalit so'z ishlatiladi?", "async", "thread", "go", "spawn", "C", "`go fn()` funksiyani alohida goroutine sifatida ishga tushiradi."),
                    ("Go'da qisqa o'zgaruvchi e'lon qilish operatori qaysi?", "=", ":=", "==", "var=", "B", "`:=` turni avtomatik aniqlab o'zgaruvchi yaratadi."),
                    ("Go dasturi bajarilishi uchun qaysi paket va funksiya bo'lishi shart?", "package app / start()", "package main / main()", "package go / run()", "package init / init()", "B", "Ijro etiluvchi Go dasturi `package main` va `func main()` dan boshlanadi."),
                ],
            },
            {
                'slug': 'systems-final-exam',
                'title': "[Qiyin] Tizimli Dasturlash (C++, Java, Go) — Yakuniy Imtihon",
                'assignment_type': AssignmentType.ASSESSMENT,
                'submission_format': SubmissionFormat.QUIZ,
                'language': langs['cpp'],
                'section': sections['cpp'],
                'course': courses['systems-engineering-course'],
                'book': None,
                'xp_reward': 150,
                'order': 12,
                'description': "Tizimli dasturlash o'quv yo'lining yakuniy nazorat imtihoni (C++, Java va Go bo'yicha kompleks savollar).",
                'questions': [
                    ("Qaysi tillar statik tiplangan (statically typed) hisoblanadi?", "Faqat Python", "C++, Java va Go", "Faqat JavaScript", "Python va SQL", "B", "C++, Java va Go kompilyatsiya bosqichida tiplarni qat'iy tekshiradi."),
                    ("Go tilida xatolarni boshqarishning asosiy idiomatik usuli qaysi?", "try/catch bloklari", "Ko'p qiymat qaytarish va `error` ni tekshirish", "Faqat `panic`", "Global o'zgaruvchi", "B", "Go funksiyalari `(natija, err)` qaytaradi va `if err != nil` bilan tekshiriladi."),
                    ("Java'da `final` o'zgaruvchi nimani anglatadi?", "Qiymati qayta o'zgartirilmaydi", "Faqat siklda ishlaydi", "Null bo'lishi shart", "Avtomatik o'chiriladi", "A", "`final` o'zgarmas konstanta e'lon qiladi."),
                ],
            },
        ]

        assignments = {}
        for spec in asg_specs:
            asg, _ = Assignment.objects.update_or_create(
                slug=spec['slug'],
                defaults={
                    'title': spec['title'],
                    'assignment_type': spec['assignment_type'],
                    'submission_format': spec['submission_format'],
                    'language': spec['language'],
                    'section': spec['section'],
                    'course': spec['course'],
                    'book': spec.get('book'),
                    'description': spec['description'],
                    'sample_input': spec.get('sample_input', ''),
                    'sample_output': spec.get('sample_output', ''),
                    'expected_output': spec.get('expected_output', ''),
                    'required_function_name': spec.get('required_function_name', ''),
                    'reference_solution': spec.get('reference_solution', ''),
                    'xp_reward': spec['xp_reward'],
                    'order': spec['order'],
                    'status': ContentStatus.PUBLISHED,
                    'is_open': True,
                },
            )
            assignments[spec['slug']] = asg

            # Kodli vazifa: namuna kirish/chiqishni test keysga aylantirish (bitta umumiy baholash tizimi)
            if spec['submission_format'] == SubmissionFormat.CODE:
                expected = (spec.get('expected_output') or spec.get('sample_output') or '').strip()
                if expected:
                    AssignmentTestCase.objects.update_or_create(
                        assignment=asg, order=1,
                        defaults={'stdin': spec.get('sample_input', ''), 'expected_output': expected, 'is_hidden': False},
                    )
                for t_idx, (stdin_v, out_v) in enumerate(spec.get('hidden_tests', []), start=2):
                    AssignmentTestCase.objects.update_or_create(
                        assignment=asg, order=t_idx,
                        defaults={'stdin': stdin_v, 'expected_output': out_v, 'is_hidden': True},
                    )

            if spec.get('questions'):
                valid_orders = set()
                for q_idx, (qt, ca, cb, cc, cd, corr, expl) in enumerate(spec['questions'], start=1):
                    valid_orders.add(q_idx)
                    AssignmentQuestion.objects.update_or_create(
                        assignment=asg,
                        order=q_idx,
                        defaults={
                            'question_text': qt,
                            'choice_a': ca,
                            'choice_b': cb,
                            'choice_c': cc,
                            'choice_d': cd,
                            'correct_choice': corr,
                            'explanation': expl,
                        },
                    )
                asg.questions.exclude(order__in=valid_orders).delete()

        return assignments

    def _seed_learning_paths(self, langs, sections, books, materials, labs, assignments):
        path_specs = [
            {
                'slug': 'python-backend-data-track',
                'title': "Python Backend va Ma'lumotlar Muhandisi",
                'description': "Think Python va Database Design ochiq darsliklari asosida Python + SQL bo'yicha noldan amaliy ko'nikmagacha to'liq yo'nalish.",
                'language': langs['python'],
                'section': sections['python'],
                'icon': 'bi-filetype-py',
                'order': 1,
                'enforce_sequential': False,
                'steps': [
                    (1, LearningPathStep.StepType.BOOK, {'book': books['think-python-3e']}, True),
                    (2, LearningPathStep.StepType.MATERIAL, {'material': materials['python-algoritmik-xarita']}, True),
                    (3, LearningPathStep.StepType.BOOK, {'book': books['database-design-2e']}, True),
                    (4, LearningPathStep.StepType.LAB, {'lab_task': labs['py-sum-two']}, True),
                    (5, LearningPathStep.StepType.LAB, {'lab_task': labs['sql-tashkent-students']}, True),
                    (6, LearningPathStep.StepType.ASSIGNMENT, {'assignment': assignments['py-backend-final-exam']}, True),
                ],
            },
            {
                'slug': 'javascript-web-track',
                'title': "JavaScript & Node.js Web Dasturlash",
                'description': "Eloquent JavaScript ochiq darsligi, Node.js amaliy laboratoriyalari va ES6+ sinovlari orqali web dasturchi tayyorlash yo'li.",
                'language': langs['javascript'],
                'section': sections['javascript'],
                'icon': 'bi-filetype-js',
                'order': 2,
                'enforce_sequential': False,
                'steps': [
                    (1, LearningPathStep.StepType.BOOK, {'book': books['eloquent-javascript-4e']}, True),
                    (2, LearningPathStep.StepType.MATERIAL, {'material': materials['js-es6-qollanma']}, True),
                    (3, LearningPathStep.StepType.LAB, {'lab_task': labs['js-sum-two']}, True),
                    (4, LearningPathStep.StepType.LAB, {'lab_task': labs['js-array-max']}, True),
                    (5, LearningPathStep.StepType.ASSIGNMENT, {'assignment': assignments['js-web-final-exam']}, True),
                ],
            },
            {
                'slug': 'systems-programming-track',
                'title': "Tizimli Dasturlash: C++, Java va Go",
                'description': "Statik tiplangan yuqori unumdor tillar (Think C++, Think Java, Intro to Go) bo'yicha nazariya va laboratoriya dasturi.",
                'language': langs['cpp'],
                'section': sections['cpp'],
                'icon': 'bi-cpu',
                'order': 3,
                'enforce_sequential': False,
                'steps': [
                    (1, LearningPathStep.StepType.BOOK, {'book': books['think-cpp']}, True),
                    (2, LearningPathStep.StepType.BOOK, {'book': books['think-java-2e']}, True),
                    (3, LearningPathStep.StepType.BOOK, {'book': books['intro-to-programming-in-go']}, True),
                    (4, LearningPathStep.StepType.LAB, {'lab_task': labs['cpp-sum-two']}, True),
                    (5, LearningPathStep.StepType.LAB, {'lab_task': labs['java-hello-world']}, True),
                    (6, LearningPathStep.StepType.LAB, {'lab_task': labs['go-hello-world']}, True),
                    (7, LearningPathStep.StepType.ASSIGNMENT, {'assignment': assignments['systems-final-exam']}, True),
                ],
            },
        ]

        paths = {}
        for spec in path_specs:
            path, _ = LearningPath.objects.update_or_create(
                slug=spec['slug'],
                defaults={
                    'title': spec['title'],
                    'description': spec['description'],
                    'language': spec['language'],
                    'section': spec['section'],
                    'icon': spec['icon'],
                    'order': spec['order'],
                    'enforce_sequential': spec['enforce_sequential'],
                    'status': ContentStatus.PUBLISHED,
                    'is_active': True,
                },
            )
            paths[spec['slug']] = path

            valid_orders = set()
            for step_ord, step_type, target_dict, is_req in spec['steps']:
                valid_orders.add(step_ord)
                defaults = {
                    'step_type': step_type,
                    'book': target_dict.get('book'),
                    'material': target_dict.get('material'),
                    'lab_task': target_dict.get('lab_task'),
                    'assignment': target_dict.get('assignment'),
                    'is_required': is_req,
                }
                LearningPathStep.objects.update_or_create(
                    path=path,
                    order=step_ord,
                    defaults=defaults,
                )
            path.steps.exclude(order__in=valid_orders).delete()

        return paths

    def _seed_demo_accounts(self, books, materials, labs, assignments):
        admin, _ = User.objects.update_or_create(
            phone='+998901000001',
            defaults={
                'full_name': 'Demo Administrator',
                'role': User.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
                'is_active': True,
            },
        )
        admin.set_password('DemoAdmin2026!')
        admin.save()

        student_new, _ = User.objects.update_or_create(
            phone='+998902000001',
            defaults={
                'full_name': 'Azizbek Karimov',
                'role': User.Role.STUDENT,
                'is_staff': False,
                'is_superuser': False,
                'is_active': True,
                'xp': 0,
                'streak_days': 1,
                'total_study_minutes': 0,
            },
        )
        student_new.set_password('DemoStudent2026!')
        student_new.save()

        student_active, _ = User.objects.update_or_create(
            phone='+998902000002',
            defaults={
                'full_name': 'Madina Tursunova',
                'role': User.Role.STUDENT,
                'is_staff': False,
                'is_superuser': False,
                'is_active': True,
                'xp': 90,
                'streak_days': 4,
                'total_study_minutes': 18,
                'last_activity_date': timezone.now().date(),
            },
        )
        student_active.set_password('DemoStudent2026!')
        student_active.save()

        # Faol demo talaba uchun idempotent namuna o'qish progressi (Think Python 1-bob tugatilgan, 2-bob jarayonda)
        now = timezone.now()
        tp_book = books['think-python-3e']
        ch1 = tp_book.chapters.filter(chapter_number=1).first()
        ch2 = tp_book.chapters.filter(chapter_number=2).first()
        if ch1:
            UserChapterProgress.objects.update_or_create(
                user=student_active,
                chapter=ch1,
                defaults={
                    'is_completed': True,
                    'reading_seconds': 540,
                    'max_scroll_percent': 100,
                    'completed_at': now,
                },
            )
        if ch2:
            UserChapterProgress.objects.update_or_create(
                user=student_active,
                chapter=ch2,
                defaults={
                    'is_completed': False,
                    'reading_seconds': 240,
                    'max_scroll_percent': 60,
                },
            )
        mat1 = materials.get('python-algoritmik-xarita')
        if mat1:
            UserMaterialProgress.objects.update_or_create(
                user=student_active,
                material=mat1,
                defaults={
                    'is_completed': True,
                    'active_seconds': 300,
                    'max_scroll_percent': 100,
                    'completed_at': now,
                },
            )
        DailyActivity.objects.update_or_create(
            user=student_active,
            date=now.date(),
            defaults={'chapters_read': 1, 'problems_solved': 1, 'minutes_spent': 18},
        )

        # Faol talabaning 1 ta yechilgan Python labi (idempotent)
        py_lab = labs['py-sum-two']
        prog, created = UserTaskProgress.objects.get_or_create(
            user=student_active,
            task=py_lab,
            defaults={'attempts_count': 1, 'is_solved': True, 'first_solved_at': now},
        )
        if created or not prog.last_submission:
            sub = Submission.objects.create(
                user=student_active,
                task=py_lab,
                code="def solve(a, b):\n    return a + b\n",
                status='accepted',
                is_passed=True,
                stdout='10',
                execution_time_ms=14,
                passed_tests_count=3,
                total_tests_count=3,
                is_run_only=False,
            )
            prog.last_submission = sub
            prog.is_solved = True
            prog.save()

        # Faol talabaning 1 ta topshirilgan quiz vazifasi (idempotent)
        py_quiz = assignments['py-basics-quiz']
        if not AssignmentSubmission.objects.filter(user=student_active, assignment=py_quiz).exists():
            AssignmentSubmission.objects.create(
                user=student_active,
                assignment=py_quiz,
                score=100,
                max_score=100,
                is_passed=True,
                feedback="3 ta savoldan 3 tasiga to'g'ri javob berildi (100%).",
            )

        return [admin, student_new, student_active]
