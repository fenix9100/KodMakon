"""
Interfeys tarjimalarini yig'ish va kompilyatsiya qilish (uz -> en, ru).

Asl matnlar (msgid) shablonlarda o'zbekcha yozilgan: {% translate "..." %}.
Skript:
  1) templates/ dagi barcha {% translate %} va {% blocktranslate %} matnlarini topadi;
  2) quyidagi lug'atda tarjimasi yo'q matn bo'lsa — xato beradi (unutilgan tarjima qolmasin);
  3) locale/<til>/LC_MESSAGES/django.po va django.mo fayllarini yozadi.
GNU gettext (msgfmt) talab qilinmaydi — .mo fayl shu yerda yoziladi.

Ishlatish:  python scripts/build_translations.py
"""
import re
import struct
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

T = {
    "Asosiy qismga o'tish": ("Skip to main content", "Перейти к содержимому"),
    "Asosiy menyu": ("Main menu", "Главное меню"),
    "Asosiy bo‘limlar": ("Main sections", "Основные разделы"),
    "Menyuni yig‘ish": ("Collapse menu", "Свернуть меню"),
    "O'qish": ("Learn", "Обучение"),
    "Amaliyot": ("Practice", "Практика"),
    "Hamjamiyat": ("Community", "Сообщество"),
    "Boshqaruv": ("Admin", "Управление"),
    "Bosh sahifa": ("Home", "Главная"),
    "O'quv yo'llari": ("Learning paths", "Учебные треки"),
    "Yo'llar": ("Paths", "Треки"),
    "Laboratoriya": ("Labs", "Лаборатория"),
    "Lab": ("Labs", "Лаб."),
    "Vazifalar va testlar": ("Assignments & tests", "Задания и тесты"),
    "Vazifalar": ("Tasks", "Задания"),
    "Mashqlar": ("Exercises", "Упражнения"),
    "Terminal": ("Terminal", "Терминал"),
    "Faollar reytingi": ("Leaderboard", "Рейтинг"),
    "Reyting": ("Leaderboard", "Рейтинг"),
    "Natijalarim": ("My results", "Мои результаты"),
    "Profil": ("Profile", "Профиль"),
    "Boshqaruv markazi": ("Dashboard", "Панель управления"),
    "Kitoblar": ("Books", "Книги"),
    "Lab mashqlari": ("Lab tasks", "Лабораторные задачи"),
    "Topshiriqlar": ("Submissions", "Сданные работы"),
    "Mashq javoblari": ("Exercise answers", "Ответы на упражнения"),
    "Statistika": ("Statistics", "Статистика"),
    "Administrator": ("Administrator", "Администратор"),
    "O'quvchi sinov rejimi": ("Student preview", "Режим ученика"),
    "Sozlamalar": ("Settings", "Настройки"),
    "Chiqish": ("Log out", "Выйти"),
    "Kirish": ("Log in", "Войти"),
    "Ro'yxatdan o'tish": ("Sign up", "Регистрация"),
    "Kitob, mashq yoki vazifa qidirish…": ("Search books, labs or assignments…", "Поиск книг, задач и заданий…"),
    "Qidiruv": ("Search", "Поиск"),
    "Til": ("Language", "Язык"),
    "Yorug‘ / qorong‘i mavzu": ("Light / dark theme", "Светлая / тёмная тема"),
    "Menyu": ("Menu", "Меню"),
    "O'quvchi sinov rejimi: natijalar reyting va baholashga yozilmaydi.":
        ("Student preview: results are not saved to the leaderboard or grades.",
         "Режим ученика: результаты не попадают в рейтинг и оценки."),
    "Ro'yxat": ("List", "Список"),
    "Rejimdan chiqish": ("Exit preview", "Выйти из режима"),
    "Yopish": ("Close", "Закрыть"),
    "Kod izolyatsiyalangan muhitda bajariladi": ("Code runs in an isolated sandbox", "Код выполняется в изолированной среде"),
    "%(n)s kun ketma-ket": ("%(n)s-day streak", "серия %(n)s дн."),
    # Xato / holat sahifalari
    "Sahifa topilmadi": ("Page not found", "Страница не найдена"),
    "Manzil noto‘g‘ri yozilgan yoki sahifa o‘chirilgan bo‘lishi mumkin.":
        ("The address may be mistyped, or the page has been removed.", "Возможно, адрес набран с ошибкой или страница удалена."),
    "Bosh sahifaga qaytish": ("Back to home", "На главную"),
    "Ruxsat yo‘q": ("Access denied", "Доступ запрещён"),
    "Bu sahifaga kirish ruxsati yo‘q": ("You don't have access to this page", "У вас нет доступа к этой странице"),
    "Sahifa boshqa rol uchun mo‘ljallangan yoki tizimga boshqa hisob bilan kirgansiz.":
        ("This page is meant for another role, or you are signed in with a different account.",
         "Страница предназначена для другой роли, или вы вошли под другой учётной записью."),
    "Hech narsa topilmadi": ("Nothing found", "Ничего не найдено"),
    "Yuklanmoqda…": ("Loading…", "Загрузка…"),
}
LANGS = {'en': 0, 'ru': 1}

TRANS_RE = re.compile(r"""\{%\s*(?:translate|trans)\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
BLOCK_RE = re.compile(r"\{%\s*blocktranslate(?:\s+with\s+([^%]*?))?\s*%\}(.*?)\{%\s*endblocktranslate\s*%\}", re.S)


def collect():
    found = set()
    for f in (BASE / 'templates').rglob('*.html'):
        text = f.read_text(encoding='utf-8')
        for m in TRANS_RE.finditer(text):
            found.add(m.group(1) if m.group(1) is not None else m.group(2))
        for m in BLOCK_RE.finditer(text):
            body = m.group(2)
            if '{% plural %}' in body:
                body = body.split('{% plural %}')[0]
            found.add(re.sub(r"\{\{\s*(\w+)\s*\}\}", r"%(\1)s", body).strip())
    return found


def po_escape(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def write_mo(path, catalog):
    keys = sorted(catalog)
    ids = b''.join(k.encode('utf-8') + b'\0' for k in keys)
    strs = b''.join(catalog[k].encode('utf-8') + b'\0' for k in keys)
    n = len(keys)
    keystart = 7 * 4 + 16 * n
    valuestart = keystart + len(ids)
    koffsets, voffsets, ko, vo = [], [], 0, 0
    for k in keys:
        kb, vb = k.encode('utf-8'), catalog[k].encode('utf-8')
        koffsets += [len(kb), keystart + ko]
        voffsets += [len(vb), valuestart + vo]
        ko += len(kb) + 1
        vo += len(vb) + 1
    out = struct.pack('Iiiiiii', 0x950412de, 0, n, 7 * 4, 7 * 4 + n * 8, 0, 0)
    out += struct.pack(f'{2 * n}i', *koffsets) + struct.pack(f'{2 * n}i', *voffsets) + ids + strs
    path.write_bytes(out)


def main():
    found = collect()
    missing = sorted(m for m in found if m not in T)
    if missing:
        print("TARJIMASI YO'Q matnlar (lug'atga qo'shing):")
        for m in missing:
            print('  -', m)
        sys.exit(1)
    unused = sorted(k for k in T if k not in found)
    for lang, idx in LANGS.items():
        d = BASE / 'locale' / lang / 'LC_MESSAGES'
        d.mkdir(parents=True, exist_ok=True)
        catalog = {'': f'Content-Type: text/plain; charset=UTF-8\nLanguage: {lang}\n'}
        lines = ['msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"', f'"Language: {lang}\\n"', '']
        for k in sorted(T):
            catalog[k] = T[k][idx]
            lines += [f'msgid "{po_escape(k)}"', f'msgstr "{po_escape(T[k][idx])}"', '']
        (d / 'django.po').write_text('\n'.join(lines), encoding='utf-8')
        write_mo(d / 'django.mo', catalog)
        print(f"{lang}: {len(T)} ta matn -> {d / 'django.mo'}")
    print(f"Shablonlarda {len(found)} ta tarjima qilinadigan matn; hammasining tarjimasi bor.")
    if unused:
        print(f"(Lug'atda shablonlarda ishlatilmayotgan {len(unused)} ta matn bor — zaxira uchun saqlanadi.)")


if __name__ == '__main__':
    main()
