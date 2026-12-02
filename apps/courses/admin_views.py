import json
import re
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.contrib import messages
from django.utils.text import slugify
from django.utils import timezone
from django.db import transaction
from django.db.models import Count, Q, Max
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts.models import User
from apps.accounts.decorators import admin_required
from apps.courses.models import (
    Section, Course, Book, Chapter, Material, MaterialType,
    LearningPath, LearningPathStep, UserChapterProgress, UserMaterialProgress, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, AssignmentType, SubmissionFormat
)
from apps.courses.services import (validate_material_upload, is_step_completed_by_user, detect_material_type,
                                   create_material_from_upload, sanitize_uploaded_filename, TYPE_LABELS,
                                   title_from_filename)
from apps.laboratory.models import LabTask, LabLanguage, TaskTestCase
from apps.results.models import Submission, UserTaskProgress


# O'zbek va rus kirill alifbosini lotin harflariga o'girish jadvali
CYRILLIC_TO_LATIN_MAP = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
    'ж': 'j', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'x', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sh', 'ъ': '',
    'ы': 'i', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'ў': 'o', 'қ': 'q', 'ғ': 'g', 'ҳ': 'h',
}


def transliterate_uzbek(text: str) -> str:
    if not text:
        return ""
    res = []
    for ch in text:
        low = ch.lower()
        if low in CYRILLIC_TO_LATIN_MAP:
            res.append(CYRILLIC_TO_LATIN_MAP[low])
        else:
            res.append(ch)
    return "".join(res)


def make_unique_slug(model_cls, raw_slug: str, fallback_title: str, instance_id=None, extra_filters=None):
    """
    1. Agar raw_slug berilgan bo'lsa, uni transliteratsiya va slugify qiladi, aks holda fallback_title'dan yasaydi.
    2. Agar natija hali ham bo'sh bo'lsa (masalan faqat emoji), None qaytaradi.
    3. Agar explicit raw_slug kiritilmagan bo'lsa va slug band bo'lsa, oxiriga -2, -3 qo'shib noyob qiladi.
    """
    source = (raw_slug or "").strip() or (fallback_title or "").strip()
    base_slug = slugify(transliterate_uzbek(source))[:180]
    if not base_slug:
        return None

    # Agar foydalanuvchi o'zi qo'lda aniq slug kiritgan bo'lsa, uni o'zgartirmasdan qaytaramiz (dublikat tekshiruvi view'da xabar berishi uchun)
    if (raw_slug or "").strip():
        return base_slug

    candidate = base_slug
    counter = 2
    qs = model_cls.objects.all()
    if extra_filters:
        qs = qs.filter(**extra_filters)
    if instance_id is not None:
        qs = qs.exclude(id=instance_id)

    while qs.filter(slug=candidate).exists():
        candidate = f"{base_slug}-{counter}"
        counter += 1
    return candidate


def parse_int_field(raw_val, field_label: str, min_val: int = 0, max_val: int = 10000, default: int = 0):
    """
    Son maydonini xavfsiz o'qish va chegarasini tekshirish (OverflowError va manfiy sonlardan himoya).
    Qaytaradi: (qiymat, xato_xabari_yoki_None)
    """
    if raw_val is None or str(raw_val).strip() == "":
        return default, None
    s = str(raw_val).strip()
    try:
        val = int(s)
    except (ValueError, TypeError):
        return default, f"«{field_label}» maydoniga faqat butun son kiritilishi kerak."

    if val < min_val or val > max_val:
        return default, f"«{field_label}» qiymati {min_val} va {max_val} oralig'ida bo'lishi shart."
    return val, None


# -------------------------------------------------------------
# 1. BOSHQARUV MARKAZI (Dashboard)
# -------------------------------------------------------------
@admin_required
def admin_dashboard_view(request):
    total_books = Book.objects.count()
    published_books = Book.objects.filter(status=ContentStatus.PUBLISHED).count()
    draft_books = Book.objects.filter(status=ContentStatus.DRAFT).count()

    total_chapters = Chapter.objects.count()
    total_materials = Material.objects.count()
    total_paths = LearningPath.objects.count()
    published_paths = LearningPath.objects.filter(status=ContentStatus.PUBLISHED).count()

    total_labs = LabTask.objects.count()
    published_labs = LabTask.objects.filter(status=ContentStatus.PUBLISHED).count()
    draft_labs = LabTask.objects.filter(status=ContentStatus.DRAFT).count()

    total_assignments = Assignment.objects.count()
    published_assignments = Assignment.objects.filter(status=ContentStatus.PUBLISHED).count()

    total_students = User.objects.filter(role=User.Role.STUDENT).count()
    total_submissions = Submission.objects.filter(is_run_only=False).count() + AssignmentSubmission.objects.count()

    # So'nggi topshirilgan ishlar
    recent_submissions = Submission.objects.filter(is_run_only=False).select_related(
        'user', 'task', 'task__language'
    ).order_by('-submitted_at')[:8]

    languages_stats = []
    for lang in LabLanguage.objects.all().order_by('order', 'name'):
        cnt = Book.objects.filter(language=lang, status=ContentStatus.PUBLISHED).count()
        languages_stats.append({'language': lang, 'books_count': cnt, 'can_publish_path': cnt >= 2})

    context = {
        'total_books': total_books,
        'published_books': published_books,
        'draft_books': draft_books,
        'total_chapters': total_chapters,
        'total_materials': total_materials,
        'total_paths': total_paths,
        'published_paths': published_paths,
        'total_labs': total_labs,
        'published_labs': published_labs,
        'draft_labs': draft_labs,
        'total_assignments': total_assignments,
        'published_assignments': published_assignments,
        'total_students': total_students,
        'total_submissions': total_submissions,
        'recent_submissions': recent_submissions,
        'languages_stats': languages_stats,
    }
    return render(request, 'admin_panel/dashboard.html', context)


# -------------------------------------------------------------
# 2. KITOBLAR BOSHQARUVI (Books)
# -------------------------------------------------------------
@admin_required
def admin_books_list_view(request):
    books = Book.objects.select_related('section', 'language').prefetch_related('chapters', 'materials', 'lab_tasks', 'assignments').order_by('order', 'title')
    languages_stats = []
    for lang in LabLanguage.objects.all().order_by('order', 'name'):
        cnt = Book.objects.filter(language=lang, status=ContentStatus.PUBLISHED).count()
        languages_stats.append({'language': lang, 'books_count': cnt, 'can_publish_path': cnt >= 2})
    return render(request, 'admin_panel/books_list.html', {'books': books, 'languages_stats': languages_stats})


def _sync_book_labs_and_assignments(request, book):
    """Kitob formasidan tanlangan laboratoriya va vazifalarni shu kitobga biriktiradi."""
    if 'sync_attachments' in request.POST:
        lab_ids = [int(x) for x in request.POST.getlist('attached_labs') if str(x).isdigit()]
        asg_ids = [int(x) for x in request.POST.getlist('attached_assignments') if str(x).isdigit()]
        # Avval shu kitobga biriktirilganlarni bo'shatib, yangi tanlanganlarni biriktiramiz
        LabTask.objects.filter(book=book).exclude(id__in=lab_ids).update(book=None)
        if lab_ids:
            LabTask.objects.filter(id__in=lab_ids).update(book=book)
        Assignment.objects.filter(book=book).exclude(id__in=asg_ids).update(book=None)
        if asg_ids:
            Assignment.objects.filter(id__in=asg_ids).update(book=book)


@admin_required
def admin_book_create_view(request):
    sections = Section.objects.all().order_by('name')
    languages = LabLanguage.objects.all().order_by('order', 'name')
    all_labs = LabTask.objects.all().order_by('title')
    all_assignments = Assignment.objects.all().order_by('title')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        slug = make_unique_slug(Book, raw_slug, title)
        section_id = request.POST.get('section')
        language_id = request.POST.get('language')
        author = request.POST.get('author', '').strip()
        license_name = request.POST.get('license_name', '').strip()
        source_url = request.POST.get('source_url', '').strip()
        description = request.POST.get('description', '').strip()
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
        is_public_free = 'is_public_free' in request.POST
        badge_label = request.POST.get('badge_label', '').strip()

        if not title:
            messages.error(request, "Kitob sarlavhasi kiritilishi shart.")
        elif not slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif not section_id or not str(section_id).isdigit() or not Section.objects.filter(id=int(section_id)).exists():
            messages.error(request, "Bo'lim (kategoriya) tanlanishi shart.")
        elif Book.objects.filter(slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatori (slug) allaqachon mavjud. Iltimos, boshqa slug tanlang.")
        else:
            section = Section.objects.get(id=int(section_id))
            lang = LabLanguage.objects.filter(id=int(language_id)).first() if (language_id and str(language_id).isdigit()) else None
            if not lang and section.execution_language_hint:
                lang = LabLanguage.objects.filter(code=section.execution_language_hint).first()

            book = Book.objects.create(
                title=title,
                slug=slug,
                section=section,
                language=lang,
                author=author,
                license_name=license_name,
                source_url=source_url,
                description=description,
                status=status,
                is_public_free=is_public_free,
                badge_label=badge_label
            )
            _sync_book_labs_and_assignments(request, book)
            messages.success(request, f"«{book.title}» kitobi muvaffaqiyatli yaratildi.")
            _attach_uploaded_files(request, book)
            return redirect('admin_panel:books_list')

        draft_book = {
            'title': title, 'slug': raw_slug,
            'section_id': int(section_id) if str(section_id).isdigit() else None,
            'language_id': int(language_id) if str(language_id).isdigit() else None,
            'author': author, 'license_name': license_name, 'source_url': source_url,
            'description': description, 'status': status, 'is_public_free': is_public_free, 'badge_label': badge_label
        }
        return render(request, 'admin_panel/book_form.html', {
            'sections': sections, 'languages': languages, 'all_labs': all_labs, 'all_assignments': all_assignments,
            'book': draft_book, 'is_edit': False
        })

    return render(request, 'admin_panel/book_form.html', {
        'sections': sections, 'languages': languages, 'all_labs': all_labs, 'all_assignments': all_assignments, 'is_edit': False
    })


@admin_required
def admin_book_edit_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    sections = Section.objects.all().order_by('name')
    languages = LabLanguage.objects.all().order_by('order', 'name')
    all_labs = LabTask.objects.all().order_by('title')
    all_assignments = Assignment.objects.all().order_by('title')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        new_slug = make_unique_slug(Book, raw_slug, title, instance_id=book.id)
        section_id = request.POST.get('section')
        language_id = request.POST.get('language')

        if not title:
            messages.error(request, "Kitob sarlavhasi kiritilishi shart.")
        elif not new_slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif not section_id or not str(section_id).isdigit() or not Section.objects.filter(id=int(section_id)).exists():
            messages.error(request, "Bo'lim (kategoriya) tanlanishi shart.")
        elif Book.objects.filter(slug=new_slug).exclude(id=book.id).exists():
            messages.error(request, f"«{new_slug}» identifikatori (slug) boshqa kitobda ishlatilgan.")
        else:
            book.title = title
            book.slug = new_slug
            book.section = Section.objects.get(id=int(section_id))
            book.language = LabLanguage.objects.filter(id=int(language_id)).first() if (language_id and str(language_id).isdigit()) else None
            book.author = request.POST.get('author', '').strip()
            book.license_name = request.POST.get('license_name', '').strip()
            book.source_url = request.POST.get('source_url', '').strip()
            book.description = request.POST.get('description', '').strip()
            book.status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
            book.is_public_free = 'is_public_free' in request.POST
            book.badge_label = request.POST.get('badge_label', '').strip()
            book.save()
            _sync_book_labs_and_assignments(request, book)
            _attach_uploaded_files(request, book)

            messages.success(request, f"«{book.title}» kitobi ma'lumotlari yangilandi.")
            return redirect('admin_panel:books_list')

    attached_lab_ids = set(book.lab_tasks.values_list('id', flat=True))
    attached_asg_ids = set(book.assignments.values_list('id', flat=True))
    return render(request, 'admin_panel/book_form.html', {
        'book': book, 'sections': sections, 'languages': languages,
        'all_labs': all_labs, 'all_assignments': all_assignments,
        'attached_lab_ids': attached_lab_ids, 'attached_asg_ids': attached_asg_ids,
        'is_edit': True
    })


@admin_required
@require_POST
def admin_book_delete_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    book_title = book.title
    chapters_count = book.chapters.count()
    # Bog'liq laboratoriya mashqlari on_delete=SET_NULL bo'lgani uchun saqlanib qoladi, boblar esa CASCADE o'chadi
    book.delete()
    messages.success(request, f"«{book_title}» kitobi va unga tegishli {chapters_count} ta bob o'chirildi.")
    return redirect('admin_panel:books_list')


# -------------------------------------------------------------
# 3. BOBLAR BOSHQARUVI (Chapters)
# -------------------------------------------------------------
@admin_required
def admin_chapters_list_view(request, book_slug):
    book = get_object_or_404(Book, slug=book_slug)
    chapters = book.chapters.all().order_by('order', 'chapter_number')
    return render(request, 'admin_panel/chapters_list.html', {'book': book, 'chapters': chapters})


@admin_required
def admin_chapter_create_view(request, book_slug):
    book = get_object_or_404(Book, slug=book_slug)
    next_number = book.chapters.count() + 1

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        slug = make_unique_slug(Chapter, raw_slug, title, extra_filters={'book': book})
        chapter_number, err_ch = parse_int_field(request.POST.get('chapter_number'), "Bob raqami", min_val=1, max_val=10000, default=1)
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=chapter_number)

        content = request.POST.get('content', '').strip()
        summary = request.POST.get('summary', '').strip()
        student_work = request.POST.get('student_work', '').strip()
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
        is_free_preview = 'is_free_preview' in request.POST

        if not title:
            messages.error(request, "Bob nomi kiritilishi shart.")
        elif not slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ch:
            messages.error(request, err_ch)
        elif err_ord:
            messages.error(request, err_ord)
        elif Chapter.objects.filter(book=book, slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatorli bob ushbu kitobda allaqachon mavjud.")
        else:
            word_count = len(content.split())
            chapter = Chapter.objects.create(
                book=book,
                title=title,
                slug=slug,
                chapter_number=chapter_number,
                order=order,
                word_count=word_count,
                content=content,
                summary=summary,
                student_work=student_work,
                status=status,
                is_free_preview=is_free_preview
            )
            messages.success(request, f"{chapter.chapter_number}-bob «{chapter.title}» muvaffaqiyatli saqlandi.")
            return redirect('admin_panel:chapters_list', book_slug=book.slug)

        draft_ch = {
            'title': title, 'slug': raw_slug, 'chapter_number': request.POST.get('chapter_number'),
            'order': request.POST.get('order'), 'content': content, 'summary': summary,
            'student_work': student_work, 'status': status, 'is_free_preview': is_free_preview
        }
        return render(request, 'admin_panel/chapter_form.html', {'book': book, 'chapter': draft_ch, 'next_number': next_number, 'is_edit': False})

    return render(request, 'admin_panel/chapter_form.html', {'book': book, 'next_number': next_number, 'is_edit': False})


@admin_required
def admin_chapter_edit_view(request, book_slug, chapter_slug):
    book = get_object_or_404(Book, slug=book_slug)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug)

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        new_slug = make_unique_slug(Chapter, raw_slug, title, instance_id=chapter.id, extra_filters={'book': book})
        chapter_number, err_ch = parse_int_field(request.POST.get('chapter_number'), "Bob raqami", min_val=1, max_val=10000, default=chapter.chapter_number)
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=chapter.order)

        content = request.POST.get('content', '').strip()
        summary = request.POST.get('summary', '').strip()
        student_work = request.POST.get('student_work', '').strip()
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
        is_free_preview = 'is_free_preview' in request.POST

        if not title:
            messages.error(request, "Bob nomi kiritilishi shart.")
        elif not new_slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ch:
            messages.error(request, err_ch)
        elif err_ord:
            messages.error(request, err_ord)
        elif Chapter.objects.filter(book=book, slug=new_slug).exclude(id=chapter.id).exists():
            messages.error(request, f"«{new_slug}» identifikatorli boshqa bob ushbu kitobda mavjud.")
        else:
            chapter.title = title
            chapter.slug = new_slug
            chapter.chapter_number = chapter_number
            chapter.order = order
            chapter.content = content
            chapter.summary = summary
            chapter.student_work = student_work
            chapter.status = status
            chapter.is_free_preview = is_free_preview
            chapter.word_count = len(chapter.content.split())
            chapter.save()

            messages.success(request, f"{chapter.chapter_number}-bob «{chapter.title}» yangilandi.")
            return redirect('admin_panel:chapters_list', book_slug=book.slug)

    return render(request, 'admin_panel/chapter_form.html', {'book': book, 'chapter': chapter, 'is_edit': True})


@admin_required
@require_POST
def admin_chapter_delete_view(request, book_slug, chapter_slug):
    book = get_object_or_404(Book, slug=book_slug)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug)
    ch_title = chapter.title
    chapter.delete()
    messages.success(request, f"«{ch_title}» bobi o'chirildi.")
    return redirect('admin_panel:chapters_list', book_slug=book.slug)


# -------------------------------------------------------------
# 4. LABORATORIYA MASHG'ULOTLARI (Lab Tasks)
# -------------------------------------------------------------
def _clean_choice(value, choices, default):
    return value if value in choices else default


def _parse_test_rows(request):
    """
    Formadagi test keys qatorlari: tc_id[], tc_stdin[], tc_expected[], tc_hidden[]; o'chirish: tc_delete[].
    Bo'sh qatorlar (kirish ham, natija ham bo'sh) e'tiborsiz qoldiriladi.
    """
    ids = request.POST.getlist('tc_id')
    stdins = request.POST.getlist('tc_stdin')
    expecteds = request.POST.getlist('tc_expected')
    hiddens = request.POST.getlist('tc_hidden')
    deleted = {int(x) for x in request.POST.getlist('tc_delete') if str(x).isdigit()}
    rows = []
    for idx in range(max(len(stdins), len(expecteds))):
        raw_id = ids[idx] if idx < len(ids) else ''
        tc_id = int(raw_id) if str(raw_id).isdigit() else None
        stdin = (stdins[idx] if idx < len(stdins) else '').replace('\r\n', '\n')
        expected = (expecteds[idx] if idx < len(expecteds) else '').replace('\r\n', '\n')
        hidden = (hiddens[idx] if idx < len(hiddens) else '0') == '1'
        if tc_id in deleted:
            continue
        if not stdin.strip() and not expected.strip():
            if tc_id:
                deleted.add(tc_id)
            continue
        rows.append({'id': tc_id, 'stdin': stdin.rstrip('\n'), 'expected': expected.strip('\n'), 'is_hidden': hidden})
    return rows, deleted


def _save_test_rows(model_cls, parent_field, parent, rows, deleted):
    existing = {tc.id: tc for tc in model_cls.objects.filter(**{parent_field: parent})}
    if deleted:
        model_cls.objects.filter(**{parent_field: parent}, id__in=deleted).delete()
    for order, row in enumerate(rows, start=1):
        tc = existing.get(row['id']) if row['id'] else None
        if tc is None:
            tc = model_cls(**{parent_field: parent})
        tc.stdin = row['stdin']
        tc.expected_output = row['expected']
        tc.is_hidden = row['is_hidden']
        tc.order = order
        tc.save()


def _lab_publish_problems(task, tests):
    """Nashr qilishdan oldin masala to'liqligini tekshiradi. Muammolar ro'yxatini qaytaradi."""
    from apps.sandbox.grading import parse_choice_options, parse_correct_choices, split_mutants, reorder_lines
    problems = []
    fmt = task.task_format
    if fmt in ('code_writing', 'find_bug', 'fill_blank'):
        if not tests:
            problems.append("Kamida bitta test keys kiritilmagan — talabaning kodini tekshirib bo'lmaydi.")
        elif all(t.is_hidden for t in tests):
            problems.append("Kamida bitta test ochiq (talabaga ko'rinadigan) bo'lishi kerak.")
        if any(not (t.expected_output or '').strip() for t in tests):
            problems.append("Ba'zi testlarda kutilgan natija bo'sh.")
        if fmt == 'fill_blank' and '___' not in (task.starter_code or ''):
            problems.append("«Bo'shliqni to'ldir» formatida boshlang'ich kodda ___ belgisi bo'lishi kerak.")
        if fmt == 'find_bug' and not (task.starter_code or '').strip():
            problems.append("«Xatoni top» formatida boshlang'ich kodga xatoli kod yozilishi kerak.")
    elif fmt == 'predict_output':
        if not (task.starter_code or '').strip():
            problems.append("«Natijani ayt» formatida talabaga ko'rsatiladigan kod (Boshlang'ich kod maydoni) kiritilmagan.")
        if not tests or not (tests[0].expected_output or '').strip():
            problems.append("«Natijani ayt» formatida to'g'ri javob (1-test kutilgan natijasi) kiritilmagan.")
    elif fmt == 'multiple_choice':
        options = parse_choice_options(task.choice_options)
        correct = parse_correct_choices(task.correct_choices)
        if len(options) < 2:
            problems.append("Test formatida kamida 2 ta variant kiritilishi kerak.")
        if not correct:
            problems.append("To'g'ri variant raqami kiritilmagan.")
        elif max(correct) > len(options):
            problems.append(f"To'g'ri variant raqami ({max(correct)}) variantlar sonidan ({len(options)}) katta.")
    elif fmt == 'reorder':
        if len(reorder_lines(task)) < 2:
            problems.append("«Tartibga sol» formatida to'g'ri tartibdagi kod (Etalon yechim) kamida 2 qatordan iborat bo'lishi kerak.")
    elif fmt == 'write_test':
        if task.language.code != 'python':
            problems.append("«Test yozing» formati faqat Python uchun ishlaydi.")
        if not (task.sample_solution or '').strip():
            problems.append("«Test yozing» formatida to'g'ri funksiya (Etalon yechim) kiritilmagan.")
        if not split_mutants(task.mutant_solutions):
            problems.append("«Test yozing» formatida kamida bitta xato variant kiritilmagan.")
    return problems


def _lab_all_problems(task, run_reference=True):
    """Strukturaviy muammolar + (ixtiyoriy) etalon yechimni testlarda tekshirish."""
    tests = list(task.test_cases.all().order_by('order', 'id'))
    problems = _lab_publish_problems(task, tests)
    report = None
    if run_reference:
        report = _lab_reference_report(task)
        if report and report['unavailable']:
            problems.append("Etalon yechimni tekshirib bo'lmadi: bu til uchun serverda ijro muhiti yo'q "
                            "(talabalar ham bu masalani topshira olmaydi).")
        elif report and not report['all_passed']:
            problems.append("Etalon yechim barcha testlardan o'tmadi — testlardagi kutilgan natijalar yoki etalon yechim xato.")
    return problems, report


def _lab_reference_report(task):
    from apps.sandbox.grading import reference_report, task_tests
    if task.task_format not in ('code_writing', 'find_bug', 'fill_blank') or not (task.sample_solution or '').strip():
        return None
    tests = task_tests(task)
    if not tests:
        return None
    return reference_report(task.language.code, task.sample_solution, tests,
                            function_name=(task.required_function_name or '').strip(),
                            sql_check_order=task.sql_check_order)


def _fill_expected_from_reference(task):
    """Etalon yechimni har bir testda ishga tushirib, kutilgan natijalarni yozadi."""
    from apps.sandbox.grading import generate_expected
    filled, failed = 0, []
    if task.task_format == 'predict_output':
        if task.language.code != 'python' or not (task.starter_code or '').strip():
            return 0, ["Avtomatik to'ldirish faqat Python kodi uchun ishlaydi."]
        res = generate_expected('python', task.starter_code, '')
        if res.status != 'accepted':
            return 0, [res.error_message or res.stderr[-200:]]
        tc = task.test_cases.order_by('order', 'id').first() or TaskTestCase(task=task, order=1, is_hidden=False)
        tc.expected_output = res.stdout
        tc.save()
        return 1, []
    if not (task.sample_solution or '').strip():
        return 0, ["Etalon yechim kiritilmagan."]
    fn = (task.required_function_name or '').strip()
    for idx, tc in enumerate(task.test_cases.order_by('order', 'id'), start=1):
        res = generate_expected(task.language.code, task.sample_solution, tc.stdin, function_name=fn)
        if res.status != 'accepted':
            failed.append(f"Test #{idx}: {res.error_message or res.stderr[-200:]}")
            continue
        if task.language.code == 'sql':
            from apps.sandbox.runner import sql_rows_to_text
            tc.expected_output = sql_rows_to_text(res.table_rows)
        else:
            tc.expected_output = res.stdout
        tc.save(update_fields=['expected_output'])
        filled += 1
    return filled, failed


def _lab_form_context(task=None, **extra):
    ctx = {
        'languages': LabLanguage.objects.all().order_by('order', 'name'),
        'sections': Section.objects.all().order_by('name'),
        'books': Book.objects.all().order_by('title'),
        'chapters': Chapter.objects.select_related('book').order_by('book__title', 'order', 'chapter_number'),
        'formats': LabTask.Format.choices,
        'difficulties': LabTask.Difficulty.choices,
        'statuses': ContentStatus.choices,
        'task': task,
        'test_rows': [],
    }
    if task is not None and getattr(task, 'pk', None):
        ctx['test_rows'] = [{'id': tc.id, 'stdin': tc.stdin, 'expected': tc.expected_output, 'is_hidden': tc.is_hidden}
                            for tc in task.test_cases.all().order_by('order', 'id')]
    ctx.update(extra)
    return ctx


@admin_required
def admin_lab_list_view(request):
    q = request.GET.get('q', '').strip()
    lang_id = request.GET.get('til', '').strip()
    book_id = request.GET.get('kitob', '').strip()

    tasks = LabTask.objects.select_related('language', 'section', 'book').annotate(
        tests_total=Count('test_cases', distinct=True)
    ).order_by('language__order', 'order', 'id')
    if q:
        tasks = tasks.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(topic__icontains=q))
    if lang_id and lang_id.isdigit():
        tasks = tasks.filter(language_id=int(lang_id))
    if book_id and book_id.isdigit():
        tasks = tasks.filter(book_id=int(book_id))

    page_obj = Paginator(tasks, 50).get_page(request.GET.get('page'))
    languages = LabLanguage.objects.all().order_by('order', 'name')
    books = Book.objects.all().order_by('title')
    params = request.GET.copy()
    params.pop('page', None)
    return render(request, 'admin_panel/lab_list.html', {
        'tasks': page_obj.object_list, 'page_obj': page_obj, 'query_string': params.urlencode(),
        'languages': languages, 'books': books,
        'q': q, 'current_lang': lang_id, 'current_book': book_id
    })


def _apply_lab_post(request, task):
    """POST ma'lumotlarini task obyektiga yozadi. Xatolar ro'yxatini qaytaradi (saqlamaydi)."""
    errors = []
    P = request.POST
    task.title = P.get('title', '').strip()[:200]
    raw_slug = P.get('slug', '').strip()
    task.slug = make_unique_slug(LabTask, raw_slug, task.title, instance_id=task.pk) or ''
    lang_id = P.get('language', '')
    task.language = LabLanguage.objects.filter(id=int(lang_id)).first() if str(lang_id).isdigit() else None
    sec_id, book_id, ch_id = P.get('section', ''), P.get('book', ''), P.get('chapter', '')
    task.section = Section.objects.filter(id=int(sec_id)).first() if str(sec_id).isdigit() else None
    task.book = Book.objects.filter(id=int(book_id)).first() if str(book_id).isdigit() else None
    task.chapter = Chapter.objects.filter(id=int(ch_id)).first() if str(ch_id).isdigit() else None
    task.difficulty = _clean_choice(P.get('difficulty'), LabTask.Difficulty.values, LabTask.Difficulty.EASY)
    task.task_format = _clean_choice(P.get('task_format'), LabTask.Format.values, LabTask.Format.CODE_WRITING)
    task.status = _clean_choice(P.get('status'), ContentStatus.values, ContentStatus.DRAFT)
    task.topic = P.get('topic', '').strip()[:100]
    task.xp_reward, err_xp = parse_int_field(P.get('xp_reward'), "XP mukofoti", min_val=0, max_val=1000, default=10)
    task.order, err_ord = parse_int_field(P.get('order'), "Tartib raqami", min_val=0, max_val=100000, default=task.order or 0)
    task.description = P.get('description', '').strip()
    task.starter_code = P.get('starter_code', '').replace('\r\n', '\n').rstrip()
    task.sample_solution = P.get('sample_solution', '').replace('\r\n', '\n').rstrip()
    task.required_function_name = P.get('required_function_name', '').strip()[:100]
    task.forbidden_constructs = P.get('forbidden_constructs', '').strip()[:300]
    task.hint_1 = P.get('hint_1', '').strip()[:500]
    task.hint_2 = P.get('hint_2', '').strip()[:500]
    task.sql_schema_info = P.get('sql_schema_info', '').strip()
    task.sql_check_order = 'sql_check_order' in P
    task.choice_options = P.get('choice_options', '').replace('\r\n', '\n').strip()
    task.correct_choices = P.get('correct_choices', '').strip()[:100]
    task.mutant_solutions = P.get('mutant_solutions', '').replace('\r\n', '\n').strip()

    if not task.title:
        errors.append("Masala nomi kiritilishi shart.")
    if not task.language:
        errors.append("Dasturlash tili tanlanishi shart.")
    if not task.description:
        errors.append("Masala sharti kiritilishi shart.")
    if not task.slug:
        errors.append("URL identifikatorini (slug) lotin harflarida kiriting.")
    elif LabTask.objects.filter(slug=task.slug).exclude(pk=task.pk).exists():
        errors.append(f"«{task.slug}» identifikatorli boshqa mashq mavjud. Boshqa slug tanlang yoki maydonni bo'sh qoldiring.")
    if task.required_function_name and not re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', task.required_function_name):
        errors.append("Funksiya nomi faqat lotin harflari, raqamlar va _ dan iborat bo'lishi kerak.")
    errors += [e for e in (err_xp, err_ord) if e]
    return errors


@admin_required
def admin_lab_create_view(request):
    return _admin_lab_form(request, None)


@admin_required
def admin_lab_edit_view(request, slug):
    task = get_object_or_404(LabTask, slug=slug)
    return _admin_lab_form(request, task)


def _admin_lab_form(request, task):
    is_edit = task is not None
    if request.method != 'POST':
        return render(request, 'admin_panel/lab_form.html', _lab_form_context(task, is_edit=is_edit))

    instance = task or LabTask(order=(LabTask.objects.aggregate(m=Max('order'))['m'] or 0) + 1)
    errors = _apply_lab_post(request, instance)
    rows, deleted = _parse_test_rows(request)
    action = request.POST.get('action', 'save')
    if action == 'publish':
        instance.status = ContentStatus.PUBLISHED
    if any(not r['expected'].strip() for r in rows) and action != 'fill_expected':
        errors.append("Ba'zi testlarda «Kutilgan natija» bo'sh. To'ldiring yoki «Etalondan to'ldirish» tugmasini bosing.")

    if errors:
        for e in errors:
            messages.error(request, e)
        ctx = _lab_form_context(instance, is_edit=is_edit)
        ctx['test_rows'] = rows
        return render(request, 'admin_panel/lab_form.html', ctx)

    wanted_status = instance.status
    with transaction.atomic():
        instance.save()
        _save_test_rows(TaskTestCase, 'task', instance, rows, deleted)

    report = None
    if action == 'fill_expected':
        filled, failed = _fill_expected_from_reference(instance)
        if filled:
            messages.success(request, f"{filled} ta testning kutilgan natijasi etalon yechimdan to'ldirildi.")
        for f in failed:
            messages.error(request, f)

    problems, report = _lab_all_problems(
        instance, run_reference=action in ('check', 'fill_expected') or wanted_status == ContentStatus.PUBLISHED)
    tests = list(instance.test_cases.all())

    if wanted_status == ContentStatus.PUBLISHED and problems:
        instance.status = ContentStatus.DRAFT
        instance.save(update_fields=['status'])
        messages.warning(request, "Mashq saqlandi, lekin NASHR QILINMADI (qoralama holatida qoldi). Sabablari:")
        for p in problems:
            messages.warning(request, p)
    elif problems:
        for p in problems:
            messages.info(request, f"Nashrdan oldin tuzatish kerak: {p}")
    else:
        messages.success(request, f"«{instance.title}» saqlandi ({len(tests)} ta test)."
                         + (" Talabalarga ko'rinadi." if instance.status == ContentStatus.PUBLISHED else " Holati: qoralama."))

    if action in ('check', 'fill_expected', 'save_continue') or problems:
        if action in ('check', 'fill_expected'):
            return render(request, 'admin_panel/lab_form.html',
                          _lab_form_context(instance, is_edit=True, report=report))
        return redirect('admin_panel:lab_edit', slug=instance.slug)
    return redirect('admin_panel:lab_list')


@admin_required
@require_POST
def admin_lab_delete_view(request, slug):
    task = get_object_or_404(LabTask, slug=slug)
    task_title = task.title
    solved = task.user_progresses.filter(is_solved=True).count()
    task.delete()
    messages.success(request, f"«{task_title}» laboratoriya mashqi o'chirildi" + (f" ({solved} ta talabaning yechimi bilan birga)." if solved else "."))
    return redirect('admin_panel:lab_list')


# -------------------------------------------------------------
# 5. VAZIFALAR VA SINOVLAR (Assignments)
# -------------------------------------------------------------
@admin_required
def admin_assignments_list_view(request):
    q = request.GET.get('q', '').strip()
    tur = request.GET.get('tur', '').strip()
    lang_id = request.GET.get('til', '').strip()

    assignments = Assignment.objects.select_related('course', 'section', 'language', 'book').annotate(
        q_total=Count('questions', distinct=True), tests_total=Count('test_cases', distinct=True),
        subs_total=Count('submissions', distinct=True),
    ).order_by('order', 'id')
    if q:
        assignments = assignments.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if tur in (AssignmentType.HOMEWORK, AssignmentType.ASSESSMENT):
        assignments = assignments.filter(assignment_type=tur)
    if lang_id and lang_id.isdigit():
        assignments = assignments.filter(language_id=int(lang_id))

    languages = LabLanguage.objects.all().order_by('order', 'name')
    return render(request, 'admin_panel/assignments_list.html', {
        'assignments': assignments, 'languages': languages,
        'q': q, 'current_tur': tur, 'current_lang': lang_id
    })


def _parse_question_rows(request):
    """Savollar: q_id[], q_text[], q_a[], q_b[], q_c[], q_d[], q_correct[], q_expl[]; o'chirish: q_delete[]."""
    P = request.POST
    cols = {k: P.getlist(k) for k in ('q_id', 'q_text', 'q_a', 'q_b', 'q_c', 'q_d', 'q_correct', 'q_expl')}
    deleted = {int(x) for x in P.getlist('q_delete') if str(x).isdigit()}
    rows, errors = [], []
    n = len(cols['q_text'])
    for i in range(n):
        get = lambda k: (cols[k][i] if i < len(cols[k]) else '').strip()
        raw_id = get('q_id')
        qid = int(raw_id) if raw_id.isdigit() else None
        if qid in deleted:
            continue
        text = get('q_text')
        if not text:
            if qid:
                deleted.add(qid)
            continue
        row = {'id': qid, 'text': text, 'a': get('q_a')[:300], 'b': get('q_b')[:300], 'c': get('q_c')[:300],
               'd': get('q_d')[:300], 'correct': get('q_correct').upper() or 'A', 'expl': get('q_expl')}
        num = len(rows) + 1
        if not row['a'] or not row['b']:
            errors.append(f"{num}-savol: kamida A va B variantlari to'ldirilishi shart.")
        if row['correct'] not in ('A', 'B', 'C', 'D'):
            errors.append(f"{num}-savol: to'g'ri javob A, B, C yoki D bo'lishi kerak.")
        elif not row[row['correct'].lower()]:
            errors.append(f"{num}-savol: to'g'ri javob sifatida bo'sh ({row['correct']}) variant tanlangan.")
        if row['d'] and not row['c']:
            errors.append(f"{num}-savol: D variantdan oldin C variantni to'ldiring.")
        rows.append(row)
    return rows, deleted, errors


def _save_question_rows(asg, rows, deleted):
    existing = {q.id: q for q in asg.questions.all()}
    if deleted:
        asg.questions.filter(id__in=deleted).delete()
    for order, row in enumerate(rows, start=1):
        q = existing.get(row['id']) if row['id'] else None
        if q is None:
            q = AssignmentQuestion(assignment=asg)
        q.question_text = row['text']
        q.choice_a, q.choice_b, q.choice_c, q.choice_d = row['a'], row['b'], row['c'], row['d']
        q.correct_choice = row['correct']
        q.explanation = row['expl']
        q.order = order
        q.save()


def _asg_form_context(asg=None, **extra):
    ctx = {
        'courses': Course.objects.all().order_by('title'),
        'sections': Section.objects.all().order_by('name'),
        'languages': LabLanguage.objects.all().order_by('order', 'name'),
        'books': Book.objects.all().order_by('title'),
        'statuses': ContentStatus.choices,
        'asg': asg,
        'test_rows': [],
        'question_rows': [],
    }
    if asg is not None and getattr(asg, 'pk', None):
        ctx['test_rows'] = [{'id': tc.id, 'stdin': tc.stdin, 'expected': tc.expected_output, 'is_hidden': tc.is_hidden}
                            for tc in asg.test_cases.all().order_by('order', 'id')]
        ctx['question_rows'] = [{'id': q.id, 'text': q.question_text, 'a': q.choice_a, 'b': q.choice_b,
                                 'c': q.choice_c, 'd': q.choice_d, 'correct': q.correct_choice, 'expl': q.explanation}
                                for q in asg.questions.all().order_by('order', 'id')]
    ctx.update(extra)
    return ctx


def _apply_asg_post(request, asg):
    P = request.POST
    errors = []
    asg.title = P.get('title', '').strip()[:200]
    asg.slug = make_unique_slug(Assignment, P.get('slug', '').strip(), asg.title, instance_id=asg.pk) or ''
    asg.assignment_type = _clean_choice(P.get('assignment_type'), AssignmentType.values, AssignmentType.HOMEWORK)
    asg.submission_format = _clean_choice(P.get('submission_format'), SubmissionFormat.values, SubmissionFormat.QUIZ)
    for field, model in (('course', Course), ('section', Section), ('language', LabLanguage), ('book', Book)):
        raw = P.get(field, '')
        setattr(asg, field, model.objects.filter(id=int(raw)).first() if str(raw).isdigit() else None)
    asg.description = P.get('description', '').strip()
    asg.starter_code = P.get('starter_code', '').replace('\r\n', '\n').rstrip()
    asg.reference_solution = P.get('reference_solution', '').replace('\r\n', '\n').rstrip()
    asg.required_function_name = P.get('required_function_name', '').strip()[:100]
    asg.forbidden_constructs = P.get('forbidden_constructs', '').strip()[:300]
    asg.status = _clean_choice(P.get('status'), ContentStatus.values, ContentStatus.DRAFT)
    asg.is_open = 'is_open' in P
    asg.xp_reward, e1 = parse_int_field(P.get('xp_reward'), "XP ball", min_val=0, max_val=1000, default=60)
    asg.duration_minutes, e2 = parse_int_field(P.get('duration_minutes'), "Vaqt chegarasi", min_val=0, max_val=600, default=0)
    asg.max_attempts, e3 = parse_int_field(P.get('max_attempts'), "Maksimal urinishlar", min_val=0, max_val=100, default=0)
    asg.pass_percent, e4 = parse_int_field(P.get('pass_percent'), "O'tish bali", min_val=1, max_val=100, default=60)
    asg.order, e5 = parse_int_field(P.get('order'), "Tartib raqami", min_val=0, max_val=100000, default=asg.order or 0)
    errors += [e for e in (e1, e2, e3, e4, e5) if e]
    if not asg.title:
        errors.append("Sarlavha kiritilishi shart.")
    if not asg.description:
        errors.append("Topshiriq sharti kiritilishi shart.")
    if not asg.slug:
        errors.append("URL identifikatorini (slug) lotin harflarida kiriting.")
    elif Assignment.objects.filter(slug=asg.slug).exclude(pk=asg.pk).exists():
        errors.append(f"«{asg.slug}» identifikatorli boshqa topshiriq mavjud.")
    if asg.submission_format == SubmissionFormat.CODE and not asg.language:
        errors.append("Kodli vazifa uchun dasturlash tili tanlanishi shart.")
    return errors


@admin_required
def admin_assignment_create_view(request):
    return _admin_assignment_form(request, None)


@admin_required
def admin_assignment_edit_view(request, slug):
    return _admin_assignment_form(request, get_object_or_404(Assignment, slug=slug))


def _asg_publish_problems(instance, run_reference=True):
    from apps.sandbox.grading import TestSpec, reference_report
    problems, report = [], None
    if instance.submission_format == SubmissionFormat.QUIZ and not instance.questions.exists():
        problems.append("Test (savol-javob) formatida kamida bitta savol bo'lishi kerak.")
    if instance.submission_format == SubmissionFormat.CODE:
        lang = instance.language.code if instance.language else 'python'
        fn = (instance.required_function_name or '').strip()
        tests = [TestSpec(tc.stdin, tc.expected_output, tc.is_hidden)
                 for tc in instance.test_cases.all().order_by('order', 'id')]
        if tests and all(t.is_hidden for t in tests):
            problems.append("Kamida bitta test ochiq bo'lishi kerak.")
        if run_reference and tests and (instance.reference_solution or '').strip():
            report = reference_report(lang, instance.reference_solution, tests, function_name=fn)
            if report['unavailable']:
                problems.append("Etalon yechimni tekshirib bo'lmadi: bu til uchun serverda ijro muhiti yo'q.")
            elif not report['all_passed']:
                problems.append("Etalon yechim barcha testlardan o'tmadi.")
    return problems, report


def _admin_assignment_form(request, asg):
    from apps.courses.models import AssignmentTestCase
    from apps.sandbox.grading import TestSpec, reference_report, generate_expected
    is_edit = asg is not None
    if request.method != 'POST':
        return render(request, 'admin_panel/assignment_form.html', _asg_form_context(asg, is_edit=is_edit))

    instance = asg or Assignment(order=(Assignment.objects.aggregate(m=Max('order'))['m'] or 0) + 1)
    action = request.POST.get('action', 'save')
    errors = _apply_asg_post(request, instance)
    if action == 'publish':
        instance.status = ContentStatus.PUBLISHED
    q_rows, q_deleted, q_errors = _parse_question_rows(request)
    t_rows, t_deleted = _parse_test_rows(request)
    errors += q_errors
    if instance.submission_format == SubmissionFormat.CODE and action != 'fill_expected' \
            and any(not r['expected'].strip() for r in t_rows):
        errors.append("Ba'zi testlarda «Kutilgan natija» bo'sh.")

    if errors:
        for e in errors:
            messages.error(request, e)
        ctx = _asg_form_context(instance, is_edit=is_edit)
        ctx['question_rows'] = q_rows
        ctx['test_rows'] = t_rows
        return render(request, 'admin_panel/assignment_form.html', ctx)

    wanted_status = instance.status
    with transaction.atomic():
        instance.save()
        _save_question_rows(instance, q_rows, q_deleted)
        _save_test_rows(AssignmentTestCase, 'assignment', instance, t_rows, t_deleted)

    report = None
    lang = instance.language.code if instance.language else 'python'
    fn = (instance.required_function_name or '').strip()
    if instance.submission_format == SubmissionFormat.CODE and action == 'fill_expected':
        if not instance.reference_solution.strip():
            messages.error(request, "Etalon yechim kiritilmagan - kutilgan natijalarni to'ldirib bo'lmaydi.")
        else:
            for idx, tc in enumerate(instance.test_cases.all().order_by('order', 'id'), start=1):
                res = generate_expected(lang, instance.reference_solution, tc.stdin, function_name=fn)
                if res.status == 'accepted':
                    from apps.sandbox.runner import sql_rows_to_text
                    tc.expected_output = sql_rows_to_text(res.table_rows) if lang == 'sql' else res.stdout
                    tc.save(update_fields=['expected_output'])
                else:
                    messages.error(request, f"Test #{idx}: {res.error_message or res.stderr[-200:]}")

    problems, report = _asg_publish_problems(
        instance, run_reference=action in ('check', 'fill_expected') or wanted_status == ContentStatus.PUBLISHED)
    if instance.submission_format == SubmissionFormat.CODE and not instance.test_cases.exists():
        messages.info(request, "Bu kodli vazifada test keyslar yo'q — javoblarni o'qituvchi «Topshiriqlar» bo'limida qo'lda baholaydi.")

    if wanted_status == ContentStatus.PUBLISHED and problems:
        instance.status = ContentStatus.DRAFT
        instance.save(update_fields=['status'])
        messages.warning(request, "Topshiriq saqlandi, lekin NASHR QILINMADI (qoralama). Sabablari:")
        for p in problems:
            messages.warning(request, p)
    else:
        for p in problems:
            messages.info(request, f"Nashrdan oldin tuzatish kerak: {p}")
        if not problems:
            messages.success(request, f"«{instance.title}» saqlandi.")

    if action in ('check', 'fill_expected'):
        return render(request, 'admin_panel/assignment_form.html', _asg_form_context(instance, is_edit=True, report=report))
    if action == 'save_continue' or problems:
        return redirect('admin_panel:assignment_edit', slug=instance.slug)
    return redirect('admin_panel:assignments_list')


@admin_required
@require_POST
def admin_assignment_delete_view(request, slug):
    asg = get_object_or_404(Assignment, slug=slug)
    asg_title = asg.title
    asg.delete()
    messages.success(request, f"«{asg_title}» topshirig'i o'chirildi.")
    return redirect('admin_panel:assignments_list')


# -------------------------------------------------------------
# 6. TALABALAR TOPSHIRIQLARI VA BAHOLASH (Submissions Audit & Grading)
# -------------------------------------------------------------
@admin_required
def admin_submissions_view(request):
    """Barcha talabalarning laboratoriya va vazifa topshiriqlari hisoboti"""
    student_id = request.GET.get('talaba', '').strip()
    status_filter = request.GET.get('holat', '').strip()

    lab_submissions = Submission.objects.filter(is_run_only=False).select_related(
        'user', 'task', 'task__language'
    ).order_by('-submitted_at')

    quiz_submissions = AssignmentSubmission.objects.select_related(
        'user', 'assignment'
    ).order_by('-submitted_at')

    if student_id:
        if student_id.isdigit():
            lab_submissions = lab_submissions.filter(user_id=int(student_id))
            quiz_submissions = quiz_submissions.filter(user_id=int(student_id))
        else:
            lab_submissions = lab_submissions.none()
            quiz_submissions = quiz_submissions.none()

    if status_filter == 'passed':
        lab_submissions = lab_submissions.filter(is_passed=True)
        quiz_submissions = quiz_submissions.filter(is_passed=True)
    elif status_filter == 'failed':
        lab_submissions = lab_submissions.filter(is_passed=False)
        quiz_submissions = quiz_submissions.filter(is_passed=False)

    students = User.objects.filter(role=User.Role.STUDENT).order_by('full_name', 'phone')

    context = {
        'lab_submissions': lab_submissions[:50],
        'quiz_submissions': quiz_submissions[:50],
        'students': students,
        'current_student': student_id,
        'current_status': status_filter,
    }
    return render(request, 'admin_panel/submissions_list.html', context)


@admin_required
@require_POST
def admin_grade_submission_view(request, submission_id):
    """O'qituvchi talabaning yuborgan vazifa/kod javobini qo'lda tekshirib baho qo'yishi"""
    sub = get_object_or_404(AssignmentSubmission, id=submission_id)
    if request.method == 'POST':
        new_score, err_score = parse_int_field(request.POST.get('score'), "Ball", min_val=0, max_val=100, default=sub.score)
        if err_score:
            messages.error(request, err_score)
            return redirect('admin_panel:submissions_list')
        is_passed = request.POST.get('is_passed') == '1' or (new_score >= 60 and request.POST.get('is_passed') != '0')
        feedback = request.POST.get('feedback', '').strip()

        already_passed = AssignmentSubmission.objects.filter(
            assignment=sub.assignment, user=sub.user, is_passed=True
        ).exclude(id=sub.id).exists()

        was_passed = sub.is_passed
        sub.score = new_score
        sub.is_passed = is_passed
        if feedback:
            sub.feedback = feedback
        elif is_passed:
            sub.feedback = "O'qituvchi tomonidan tekshirildi va tasdiqlandi."
        sub.save()

        # Agar o'qituvchi to'g'ri deb baholasa va talaba avval XP olmagan bo'lsa (hamda o'zi admin bo'lmasa)
        if is_passed and not was_passed and not already_passed:
            from apps.accounts.gamification import award_xp, refresh_badges
            award_xp(sub.user, sub.assignment.xp_reward, 'assignment', object_id=sub.assignment_id)
            refresh_badges(sub.user, only={'homework_1', 'top_student'})

        messages.success(request, f"{sub.user.full_name or sub.user.phone} topshirig'i baholandi ({new_score}%).")
    return redirect('admin_panel:submissions_list')


# -------------------------------------------------------------
# 7. O'QITUVCHI UCHUN "O'QUVCHI SINOV REJIMI" (Student Preview Hub)
# -------------------------------------------------------------
@admin_required
def admin_student_preview_hub_view(request):
    """
    O'qituvchi (Admin) o'zi tuzgan testlar, vazifalar va laboratoriya mashqlarini
    huddi o'quvchi kabi bitta markazdan ishlab tekshirib ko'rish bo'limi.
    Bu yerda bajarilgan amallar reyting va baholash tizimiga yozilmaydi!
    """
    request.session['teacher_preview_mode'] = True
    labs = LabTask.objects.select_related('language', 'section').prefetch_related('test_cases').order_by('order', 'id')
    assignments = Assignment.objects.select_related('course', 'section', 'language').prefetch_related('questions').order_by('order', 'id')

    context = {
        'labs': labs,
        'assignments': assignments,
        'is_teacher_preview': True,
    }
    return render(request, 'admin_panel/student_preview.html', context)


@admin_required
@require_POST
def admin_toggle_preview_mode_view(request):
    """O'qituvchining O'quvchi sinov rejimini yoqish yoki o'chirish"""
    action = request.POST.get('mode') or request.GET.get('mode')
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if action == 'off':
        request.session['teacher_preview_mode'] = False
        messages.info(request, "O'quvchi sinov rejimi o'chirildi. Boshqaruv markaziga qaytdingiz.")
        return redirect('admin_panel:dashboard')
    else:
        request.session['teacher_preview_mode'] = True
        messages.success(request, "O'quvchi sinov rejimi yoqildi! Endi test va laboratoriyalarni reytingga ta'sir qilmasdan sinab ko'rishingiz mumkin.")
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return redirect(next_url)
        return redirect('admin_panel:student_preview_hub')


# -------------------------------------------------------------
# 8. KITOB MATERIALLARI BOSHQARUVI (Materials: PDF, DOCX, PPTX, HTML, Video, Matn, Boshqa)
# -------------------------------------------------------------
@admin_required
def admin_materials_list_view(request, book_slug):
    book = get_object_or_404(Book, slug=book_slug)
    materials = book.materials.all().order_by('order', 'id')
    return render(request, 'admin_panel/materials_list.html', {'book': book, 'materials': materials})



def _resolve_material_type(selected, uploaded_file, external_url, text_content, existing=None):
    """
    Material turini aniqlaydi. Standart holatda («Avtomatik») fayl ichidagi imzo bo'yicha,
    fayl bo'lmasa — havola (video) yoki matn (HTML/Markdown) bo'yicha.
    Qaytaradi: (material_type, text_content, xato)
    """
    selected = selected if selected in dict(MaterialType.choices) else 'auto'
    if uploaded_file:
        mtype, err = detect_material_type(uploaded_file)
        if err:
            return None, text_content, err
        if selected == MaterialType.OTHER:
            mtype = MaterialType.OTHER          # admin ataylab "faqat yuklab olish" ni tanlagan
        if mtype == MaterialType.TEXT and not text_content:
            uploaded_file.seek(0)
            text_content = uploaded_file.read(2 * 1024 * 1024).decode('utf-8', errors='replace').replace('\r\n', '\n')
            uploaded_file.seek(0)
        uploaded_file.name = sanitize_uploaded_filename(uploaded_file.name)
        return mtype, text_content, None
    if selected != 'auto':
        mtype = selected
    elif external_url:
        mtype = MaterialType.VIDEO
    elif text_content:
        mtype = MaterialType.HTML if re.search(r'<(html|body|div|p|h[1-6]|script|style)\b', text_content, re.I) else MaterialType.TEXT
    elif existing:
        mtype = existing.material_type
    else:
        return None, text_content, "Fayl yuklang, video havolasini yoki matn kiriting."
    has_file = bool(existing and existing.file)
    if mtype in (MaterialType.PDF, MaterialType.DOCX, MaterialType.PPTX, MaterialType.OTHER) and not has_file:
        return None, text_content, f"«{MaterialType(mtype).label}» uchun fayl yuklanishi kerak."
    if mtype == MaterialType.VIDEO and not has_file and not external_url:
        return None, text_content, "Video uchun fayl yuklang yoki YouTube/Vimeo havolasini kiriting."
    if mtype in (MaterialType.HTML, MaterialType.TEXT) and not has_file and not text_content:
        return None, text_content, "Matn yoki HTML kodini kiriting (yoki fayl yuklang)."
    return mtype, text_content, None


def _attach_uploaded_files(request, book, field='book_files'):
    """Kitob formasida tanlangan fayllarni materiallar sifatida qo'shadi (turi avtomatik)."""
    files = request.FILES.getlist(field)[:30]
    if not files:
        return 0
    added = 0
    single = len(files) == 1 and not book.materials.exists()
    for f in files:
        mat, err = create_material_from_upload(book, f, title=book.title if single else "",
                                               status=ContentStatus.PUBLISHED)
        if err:
            messages.error(request, err)
        else:
            added += 1
            messages.success(request, f"«{mat.title}» qo'shildi — turi: {TYPE_LABELS.get(mat.material_type, mat.material_type)}.")
    return added


@admin_required
@require_POST
def admin_material_bulk_upload_view(request, book_slug):
    book = get_object_or_404(Book, slug=book_slug)
    if not request.FILES.getlist('files'):
        messages.error(request, "Hech qanday fayl tanlanmadi.")
    else:
        _attach_uploaded_files(request, book, field='files')
    return redirect('admin_panel:materials_list', book_slug=book.slug)


@admin_required
def admin_material_create_view(request, book_slug):
    book = get_object_or_404(Book, slug=book_slug)
    next_order = book.materials.count() + 1

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        slug = make_unique_slug(Material, raw_slug, title, extra_filters={'book': book})
        material_type = request.POST.get('material_type', 'auto')
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=next_order)
        external_url = request.POST.get('external_url', '').strip()
        text_content = request.POST.get('text_content', '').strip()
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
        uploaded_file = request.FILES.get('file')
        if not title and uploaded_file:
            title = title_from_filename(uploaded_file.name)
            slug = make_unique_slug(Material, raw_slug, title, extra_filters={'book': book})

        if not title:
            messages.error(request, "Material sarlavhasi kiritilishi shart (yoki fayl yuklang — nomi fayldan olinadi).")
        elif not slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ord:
            messages.error(request, err_ord)
        elif Material.objects.filter(book=book, slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatorli material ushbu kitobda allaqachon mavjud.")
        else:
            material_type, text_content, valid_err = _resolve_material_type(
                material_type, uploaded_file, external_url, text_content)

            if valid_err:
                messages.error(request, valid_err)
            else:
                mat = Material.objects.create(
                    book=book,
                    title=title,
                    slug=slug,
                    material_type=material_type,
                    file=uploaded_file,
                    external_url=external_url,
                    text_content=text_content,
                    order=order,
                    status=status
                )
                messages.success(request, f"«{mat.title}» ({mat.get_material_type_display()}) materiali muvaffaqiyatli qo'shildi.")
                return redirect('admin_panel:materials_list', book_slug=book.slug)

        draft_mat = {
            'title': title, 'slug': raw_slug, 'material_type': material_type,
            'order': request.POST.get('order'), 'external_url': external_url,
            'text_content': text_content, 'status': status
        }
        return render(request, 'admin_panel/material_form.html', {
            'book': book, 'material': draft_mat, 'material_types': MaterialType.choices,
            'next_order': next_order, 'is_edit': False
        })

    return render(request, 'admin_panel/material_form.html', {
        'book': book, 'material_types': MaterialType.choices,
        'next_order': next_order, 'is_edit': False
    })


@admin_required
def admin_material_edit_view(request, book_slug, material_slug):
    book = get_object_or_404(Book, slug=book_slug)
    material = get_object_or_404(Material, book=book, slug=material_slug)

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        new_slug = make_unique_slug(Material, raw_slug, title, instance_id=material.id, extra_filters={'book': book})
        material_type = request.POST.get('material_type', 'auto')
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=material.order)
        external_url = request.POST.get('external_url', '').strip()
        text_content = request.POST.get('text_content', '').strip()
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)
        uploaded_file = request.FILES.get('file')

        if not title:
            messages.error(request, "Material sarlavhasi kiritilishi shart.")
        elif not new_slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ord:
            messages.error(request, err_ord)
        elif Material.objects.filter(book=book, slug=new_slug).exclude(id=material.id).exists():
            messages.error(request, f"«{new_slug}» identifikatorli boshqa material ushbu kitobda mavjud.")
        else:
            material_type, text_content, valid_err = _resolve_material_type(
                material_type, uploaded_file, external_url, text_content, existing=material)

            if valid_err:
                messages.error(request, valid_err)
            else:
                material.title = title
                material.slug = new_slug
                material.material_type = material_type
                if uploaded_file:
                    material.file = uploaded_file
                material.external_url = external_url
                material.text_content = text_content
                material.order = order
                material.status = status
                material.save()

                messages.success(request, f"«{material.title}» materiali yangilandi.")
                return redirect('admin_panel:materials_list', book_slug=book.slug)

    return render(request, 'admin_panel/material_form.html', {
        'book': book, 'material': material, 'material_types': MaterialType.choices, 'is_edit': True
    })


@admin_required
@require_POST
def admin_material_delete_view(request, book_slug, material_slug):
    book = get_object_or_404(Book, slug=book_slug)
    material = get_object_or_404(Material, book=book, slug=material_slug)
    mat_title = material.title
    material.delete()
    messages.success(request, f"«{mat_title}» materiali o'chirildi.")
    return redirect('admin_panel:materials_list', book_slug=book.slug)


# -------------------------------------------------------------
# 9. O'QUV YO'LLARI BOSHQARUVI (Learning Paths)
# -------------------------------------------------------------
_STEP_FIELD = {
    LearningPathStep.StepType.BOOK: ('book_id', Book),
    LearningPathStep.StepType.MATERIAL: ('material_id', Material),
    LearningPathStep.StepType.LAB: ('lab_task_id', LabTask),
    LearningPathStep.StepType.ASSIGNMENT: ('assignment_id', Assignment),
}


def _save_path_builder(request, path):
    """
    Konstruktordan kelgan to'liq qadamlar ro'yxatini saqlaydi (bir martada):
    row_id[] (mavjud qadam id yoki bo'sh), row_type[], row_target[], row_req[] ('1'/'0').
    Ro'yxatda yo'q eski qadamlar o'chiriladi, tartib ro'yxatdagi o'rniga qarab beriladi.
    """
    P = request.POST
    ids, types, targets, reqs = (P.getlist(k) for k in ('row_id', 'row_type', 'row_target', 'row_req'))
    existing = {st.id: st for st in path.steps.all()}
    keep, seen, order = set(), set(), 0
    with transaction.atomic():
        for i, t in enumerate(types):
            t = (t or '').strip()
            tg = (targets[i] if i < len(targets) else '').strip()
            rid = (ids[i] if i < len(ids) else '').strip()
            req = (reqs[i] if i < len(reqs) else '1') == '1'
            if t not in _STEP_FIELD or not tg.isdigit():
                continue
            if (t, tg) in seen:
                continue                  # bir xil element ikki marta qo'shilmaydi
            seen.add((t, tg))
            field, model = _STEP_FIELD[t]
            if not model.objects.filter(id=int(tg)).exists():
                continue
            order += 1
            st = existing.get(int(rid)) if rid.isdigit() else None
            if st is None:
                st = LearningPathStep(path=path)
            st.step_type = t
            for f, _ in _STEP_FIELD.values():
                setattr(st, f, None)
            setattr(st, field, int(tg))
            st.order = order
            st.is_required = req
            st.save()
            keep.add(st.id)
        path.steps.exclude(id__in=keep).delete()
    return order


def _save_learning_path_steps(request, path):
    """Formadan yuborilgan yangi qadamlar yoki mavjud qadamlarni tahrirlash/tartiblash/o'chirish"""
    if request.POST.get('builder') == '1':
        _save_path_builder(request, path)
        return 'updated'
    # 1. Bosqichni o'chirish
    del_step_id = request.POST.get('delete_step_id')
    if del_step_id and str(del_step_id).isdigit():
        LearningPathStep.objects.filter(id=int(del_step_id), path=path).delete()
        return 'deleted'

    # 2. Yuqoriga / pastga surish
    move_up_id = request.POST.get('move_step_up_id')
    move_down_id = request.POST.get('move_step_down_id')
    if (move_up_id and str(move_up_id).isdigit()) or (move_down_id and str(move_down_id).isdigit()):
        steps = list(path.steps.all().order_by('order', 'id'))
        for idx, s in enumerate(steps):
            if s.order != idx + 1:
                s.order = idx + 1
                s.save(update_fields=['order'])
        target_id = int(move_up_id) if (move_up_id and str(move_up_id).isdigit()) else int(move_down_id)
        is_up = bool(move_up_id and str(move_up_id).isdigit())
        for idx, s in enumerate(steps):
            if s.id == target_id:
                swap_idx = idx - 1 if is_up else idx + 1
                if 0 <= swap_idx < len(steps):
                    other = steps[swap_idx]
                    s.order, other.order = other.order, s.order
                    s.save(update_fields=['order'])
                    other.save(update_fields=['order'])
                break
        return 'reordered'

    # 3. Mavjud qadamlarni tartib raqami va majburiyligini yangilash
    for step in path.steps.all():
        ord_raw = request.POST.get(f'step_order_{step.id}')
        if ord_raw is not None:
            new_ord, _ = parse_int_field(ord_raw, "Tartib", min_val=1, max_val=10000, default=step.order)
            step.order = new_ord
            step.is_required = f'step_req_{step.id}' in request.POST
            step.save(update_fields=['order', 'is_required'])

    # 4. Yangi qadam qo'shish (single form fields: new_step_type, new_step_target)
    new_type = request.POST.get('new_step_type', '').strip()
    new_target = request.POST.get('new_step_target', '').strip()
    if new_type and new_target and str(new_target).isdigit():
        target_id = int(new_target)
        next_ord, _ = parse_int_field(request.POST.get('new_step_order'), "Tartib", min_val=1, max_val=10000, default=path.steps.count() + 1)
        is_req = 'new_step_required' in request.POST or request.POST.get('new_step_required_default') == '1'
        kwargs = {'path': path, 'step_type': new_type, 'order': next_ord, 'is_required': is_req}
        valid = False
        if new_type == LearningPathStep.StepType.BOOK and Book.objects.filter(id=target_id).exists():
            kwargs['book_id'] = target_id
            valid = True
        elif new_type == LearningPathStep.StepType.MATERIAL and Material.objects.filter(id=target_id).exists():
            kwargs['material_id'] = target_id
            valid = True
        elif new_type == LearningPathStep.StepType.LAB and LabTask.objects.filter(id=target_id).exists():
            kwargs['lab_task_id'] = target_id
            valid = True
        elif new_type == LearningPathStep.StepType.ASSIGNMENT and Assignment.objects.filter(id=target_id).exists():
            kwargs['assignment_id'] = target_id
            valid = True
        if valid:
            LearningPathStep.objects.create(**kwargs)
            return 'added'

    # 5. Dinamik qadamlar ro'yxati (step_types[], step_targets[], step_orders[])
    s_types = request.POST.getlist('multi_step_type')
    s_targets = request.POST.getlist('multi_step_target')
    s_orders = request.POST.getlist('multi_step_order')
    for idx, st in enumerate(s_types):
        st = st.strip()
        tg = s_targets[idx].strip() if idx < len(s_targets) else ''
        if not st or not tg.isdigit():
            continue
        tid = int(tg)
        ord_val, _ = parse_int_field(s_orders[idx] if idx < len(s_orders) else '', "Tartib", min_val=1, max_val=10000, default=path.steps.count() + 1)
        kwargs = {'path': path, 'step_type': st, 'order': ord_val, 'is_required': True}
        if st == LearningPathStep.StepType.BOOK and Book.objects.filter(id=tid).exists():
            kwargs['book_id'] = tid
            LearningPathStep.objects.create(**kwargs)
        elif st == LearningPathStep.StepType.MATERIAL and Material.objects.filter(id=tid).exists():
            kwargs['material_id'] = tid
            LearningPathStep.objects.create(**kwargs)
        elif st == LearningPathStep.StepType.LAB and LabTask.objects.filter(id=tid).exists():
            kwargs['lab_task_id'] = tid
            LearningPathStep.objects.create(**kwargs)
        elif st == LearningPathStep.StepType.ASSIGNMENT and Assignment.objects.filter(id=tid).exists():
            kwargs['assignment_id'] = tid
            LearningPathStep.objects.create(**kwargs)
    return 'updated'


@admin_required
def admin_paths_list_view(request):
    paths = LearningPath.objects.select_related('language', 'section').prefetch_related('steps').order_by('order', 'id')
    languages_stats = []
    for lang in LabLanguage.objects.all().order_by('order', 'name'):
        cnt = Book.objects.filter(language=lang, status=ContentStatus.PUBLISHED).count()
        languages_stats.append({'language': lang, 'books_count': cnt, 'can_publish_path': cnt >= 2})
    return render(request, 'admin_panel/paths_list.html', {'paths': paths, 'languages_stats': languages_stats})



def _path_builder_data(path=None):
    """O'quv yo'li konstruktori uchun katalog (kitob, material, lab, vazifa) va mavjud qadamlar."""
    books = Book.objects.select_related('language').prefetch_related('lab_tasks', 'assignments').order_by('title')
    catalog = {'book': [], 'material': [], 'lab': [], 'assignment': []}
    for b in books:
        children = [['lab', l.id] for l in b.lab_tasks.all()] + [['assignment', a.id] for a in b.assignments.all()]
        catalog['book'].append({'id': b.id, 'title': b.title, 'draft': b.status != ContentStatus.PUBLISHED,
                                'sub': (b.language.name if b.language else "Umumiy"), 'children': children})
    for m in Material.objects.select_related('book').order_by('book__title', 'order'):
        catalog['material'].append({'id': m.id, 'title': m.title, 'draft': m.status != ContentStatus.PUBLISHED,
                                    'sub': f"{m.book.title} · {m.get_material_type_display()}"})
    for l in LabTask.objects.select_related('language').order_by('title'):
        catalog['lab'].append({'id': l.id, 'title': l.title, 'draft': l.status != ContentStatus.PUBLISHED,
                               'sub': f"{l.language.name} · {l.get_task_format_display()}"})
    for a in Assignment.objects.order_by('title'):
        catalog['assignment'].append({'id': a.id, 'title': a.title, 'draft': a.status != ContentStatus.PUBLISHED,
                                      'sub': f"{a.get_assignment_type_display()} · {a.get_submission_format_display()}"})
    steps = []
    if path is not None and getattr(path, 'pk', None):
        for st in path.steps.all().order_by('order', 'id'):
            target = st.book_id or st.material_id or st.lab_task_id or st.assignment_id
            if target:
                steps.append({'id': st.id, 'type': st.step_type, 'target': target, 'required': st.is_required})
    return {'catalog': catalog, 'steps': steps}


@admin_required
def admin_path_create_view(request):
    languages = LabLanguage.objects.all().order_by('order', 'name')
    sections = Section.objects.all().order_by('name')
    books = Book.objects.select_related('language').order_by('title')
    materials = Material.objects.select_related('book').order_by('book__title', 'order')
    labs = LabTask.objects.select_related('language').order_by('title')
    assignments = Assignment.objects.order_by('title')

    languages_stats = []
    for lang in languages:
        cnt = Book.objects.filter(language=lang, status=ContentStatus.PUBLISHED).count()
        languages_stats.append({'language': lang, 'books_count': cnt, 'can_publish_path': cnt >= 2})

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_slug = request.POST.get('slug', '').strip()
        slug = make_unique_slug(LearningPath, raw_slug, title)
        language_id = request.POST.get('language')
        section_id = request.POST.get('section')
        description = request.POST.get('description', '').strip()
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=1)
        enforce_sequential = 'enforce_sequential' in request.POST
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, ContentStatus.DRAFT)

        lang_obj = LabLanguage.objects.filter(id=int(language_id)).first() if (language_id and str(language_id).isdigit()) else None
        sec_obj = Section.objects.filter(id=int(section_id)).first() if (section_id and str(section_id).isdigit()) else None

        if not title:
            messages.error(request, "O'quv yo'li sarlavhasi kiritilishi shart.")
        elif not slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ord:
            messages.error(request, err_ord)
        elif LearningPath.objects.filter(slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatorli o'quv yo'li allaqachon mavjud.")
        else:
            path = LearningPath.objects.create(
                title=title,
                slug=slug,
                language=lang_obj,
                section=sec_obj,
                description=description,
                order=order,
                enforce_sequential=enforce_sequential,
                status=status
            )
            _save_learning_path_steps(request, path)
            messages.success(request, f"«{path.title}» o'quv yo'li muvaffaqiyatli yaratildi. Endi unga bosqichlarni qo'shishingiz mumkin.")
            return redirect('admin_panel:path_edit', slug=path.slug)

        draft_path = {
            'title': title, 'slug': raw_slug,
            'language_id': int(language_id) if (language_id and str(language_id).isdigit()) else None,
            'section_id': int(section_id) if (section_id and str(section_id).isdigit()) else None,
            'description': description,
            'order': request.POST.get('order'), 'enforce_sequential': enforce_sequential, 'status': status
        }
        return render(request, 'admin_panel/path_form.html', {
            'path': draft_path, 'languages': languages, 'sections': sections,
            'books': books, 'materials': materials, 'labs': labs, 'assignments': assignments,
            'languages_stats': languages_stats, 'is_edit': False, 'builder_data': _path_builder_data(),
        })

    return render(request, 'admin_panel/path_form.html', {
        'languages': languages, 'sections': sections,
        'books': books, 'materials': materials, 'labs': labs, 'assignments': assignments,
        'languages_stats': languages_stats, 'is_edit': False, 'builder_data': _path_builder_data(),
    })


@admin_required
def admin_path_edit_view(request, slug):
    path = get_object_or_404(LearningPath, slug=slug)
    languages = LabLanguage.objects.all().order_by('order', 'name')
    sections = Section.objects.all().order_by('name')
    books = Book.objects.select_related('language').order_by('title')
    materials = Material.objects.select_related('book').order_by('book__title', 'order')
    labs = LabTask.objects.select_related('language').order_by('title')
    assignments = Assignment.objects.order_by('title')

    languages_stats = []
    for lang in languages:
        cnt = Book.objects.filter(language=lang, status=ContentStatus.PUBLISHED).count()
        languages_stats.append({'language': lang, 'books_count': cnt, 'can_publish_path': cnt >= 2})

    if request.method == 'POST':
        # Agar faqat qadam o'chirish yoki surish bosilgan bo'lsa
        if any(k in request.POST for k in ('delete_step_id', 'move_step_up_id', 'move_step_down_id')) and not request.POST.get('title'):
            action = _save_learning_path_steps(request, path)
            if action == 'deleted':
                messages.info(request, "O'quv yo'li bosqichi o'chirildi.")
            elif action == 'reordered':
                messages.info(request, "Bosqichlar tartibi yangilandi.")
            return redirect('admin_panel:path_edit', slug=path.slug)

        title = request.POST.get('title', path.title).strip()
        raw_slug = request.POST.get('slug', path.slug).strip()
        new_slug = make_unique_slug(LearningPath, raw_slug, title, instance_id=path.id)
        language_id = request.POST.get('language')
        section_id = request.POST.get('section')
        description = request.POST.get('description', '').strip()
        order, err_ord = parse_int_field(request.POST.get('order'), "Tartib raqami", min_val=0, max_val=10000, default=path.order)
        enforce_sequential = 'enforce_sequential' in request.POST
        status = _clean_choice(request.POST.get('status'), ContentStatus.values, path.status)

        lang_obj = LabLanguage.objects.filter(id=int(language_id)).first() if (language_id and str(language_id).isdigit()) else None
        sec_obj = Section.objects.filter(id=int(section_id)).first() if (section_id and str(section_id).isdigit()) else None

        if not title:
            messages.error(request, "O'quv yo'li sarlavhasi kiritilishi shart.")
        elif not new_slug:
            messages.error(request, "URL identifikatorini (slug) lotin harflarida kiriting.")
        elif err_ord:
            messages.error(request, err_ord)
        elif LearningPath.objects.filter(slug=new_slug).exclude(id=path.id).exists():
            messages.error(request, f"«{new_slug}» identifikatorli boshqa o'quv yo'li mavjud.")
        else:
            path.title = title
            path.slug = new_slug
            path.language = lang_obj
            path.section = sec_obj
            path.description = description
            path.order = order
            path.enforce_sequential = enforce_sequential
            path.status = status
            path.save()

            step_action = _save_learning_path_steps(request, path)
            if step_action == 'added':
                messages.success(request, f"«{path.title}» yangilandi va yangi bosqich qo'shildi.")
                return redirect('admin_panel:path_edit', slug=path.slug)
            elif step_action in ('deleted', 'reordered'):
                return redirect('admin_panel:path_edit', slug=path.slug)

            messages.success(request, f"«{path.title}» o'quv yo'li muvaffaqiyatli yangilandi.")
            if request.POST.get('save_and_continue') == '1':
                return redirect('admin_panel:path_edit', slug=path.slug)
            return redirect('admin_panel:paths_list')

    steps = path.steps.select_related('book', 'material', 'lab_task', 'assignment').order_by('order', 'id')
    return render(request, 'admin_panel/path_form.html', {
        'path': path, 'steps': steps, 'languages': languages, 'sections': sections,
        'books': books, 'materials': materials, 'labs': labs, 'assignments': assignments,
        'languages_stats': languages_stats, 'is_edit': True, 'builder_data': _path_builder_data(path),
    })


@admin_required
@require_POST
def admin_path_delete_view(request, slug):
    path = get_object_or_404(LearningPath, slug=slug)
    p_title = path.title
    path.delete()
    messages.success(request, f"«{p_title}» o'quv yo'li o'chirildi.")
    return redirect('admin_panel:paths_list')


# -------------------------------------------------------------
# 10. O'QISH VAQTI VA SKROLL FOIZI STATISTIKASI (3-ISH)
# -------------------------------------------------------------
@admin_required
def admin_reading_stats_view(request):
    """
    Talabalarning har bir bob va materialni o'qishga sarflagan vaqti,
    boshlagan/tugatgan vaqti, skroll/video foizi va holati bo'yicha admin hisoboti.
    """
    book_id = request.GET.get('kitob', '').strip()
    student_id = request.GET.get('talaba', '').strip()
    date_from = request.GET.get('sana_boshi', '').strip()
    date_to = request.GET.get('sana_oxiri', '').strip()

    mat_qs = UserMaterialProgress.objects.filter(
        user__role=User.Role.STUDENT, user__is_staff=False, user__is_superuser=False
    ).select_related('user', 'material', 'material__book')

    ch_qs = UserChapterProgress.objects.filter(
        user__role=User.Role.STUDENT, user__is_staff=False, user__is_superuser=False
    ).select_related('user', 'chapter', 'chapter__book')

    if book_id and book_id.isdigit():
        bid = int(book_id)
        mat_qs = mat_qs.filter(material__book_id=bid)
        ch_qs = ch_qs.filter(chapter__book_id=bid)

    if student_id and student_id.isdigit():
        sid = int(student_id)
        mat_qs = mat_qs.filter(user_id=sid)
        ch_qs = ch_qs.filter(user_id=sid)

    if date_from:
        mat_qs = mat_qs.filter(last_read_at__date__gte=date_from)
        ch_qs = ch_qs.filter(last_read_at__date__gte=date_from)

    if date_to:
        mat_qs = mat_qs.filter(last_read_at__date__lte=date_to)
        ch_qs = ch_qs.filter(last_read_at__date__lte=date_to)

    combined_records = []
    for mp in mat_qs:
        pct = max(mp.max_scroll_percent, mp.video_watch_percent)
        combined_records.append({
            'user': mp.user,
            'book': mp.material.book,
            'item_title': mp.material.title,
            'item_type_label': mp.material.get_material_type_display(),
            'started_at': mp.started_at,
            'completed_at': mp.completed_at,
            'active_seconds': mp.active_seconds,
            'active_minutes': round(mp.active_seconds / 60, 1),
            'percent': pct,
            'is_completed': mp.is_completed,
            'last_accessed': mp.last_read_at,
        })

    for cp in ch_qs:
        combined_records.append({
            'user': cp.user,
            'book': cp.chapter.book,
            'item_title': f"{cp.chapter.chapter_number}-bob: {cp.chapter.title}",
            'item_type_label': "Kitob bobi (Markdown)",
            'started_at': cp.started_at or cp.last_read_at,
            'completed_at': cp.completed_at,
            'active_seconds': cp.reading_seconds,
            'active_minutes': round(cp.reading_seconds / 60, 1),
            'percent': cp.max_scroll_percent,
            'is_completed': cp.is_completed,
            'last_accessed': cp.last_read_at,
        })

    combined_records.sort(key=lambda r: r['last_accessed'] or timezone.now(), reverse=True)

    paginator = Paginator(combined_records, 25)
    page_number = request.GET.get('sahifa', 1)
    page_obj = paginator.get_page(page_number)

    books = Book.objects.all().order_by('title')
    students = User.objects.filter(role=User.Role.STUDENT, is_staff=False, is_superuser=False).order_by('full_name', 'phone')

    return render(request, 'admin_panel/reading_stats.html', {
        'page_obj': page_obj,
        'total_records': len(combined_records),
        'books': books,
        'students': students,
        'current_book': book_id,
        'current_student': student_id,
        'date_from': date_from,
        'date_to': date_to,
    })



# -------------------------------------------------------------
# 11. MASHQ JAVOBLARI (Talaba ishi)
# -------------------------------------------------------------
@admin_required
def admin_exercises_view(request):
    from apps.courses.models import ChapterExerciseAnswer
    status = request.GET.get('holat', 'submitted')
    answers = ChapterExerciseAnswer.objects.select_related('user', 'chapter', 'chapter__book').order_by('-updated_at')
    if status in ChapterExerciseAnswer.Status.values:
        answers = answers.filter(status=status)
    page_obj = Paginator(answers, 30).get_page(request.GET.get('page'))
    counts = {s: ChapterExerciseAnswer.objects.filter(status=s).count() for s in ChapterExerciseAnswer.Status.values}
    return render(request, 'admin_panel/exercises_list.html', {
        'page_obj': page_obj, 'answers': page_obj.object_list, 'current_status': status,
        'statuses': ChapterExerciseAnswer.Status.choices, 'counts': counts,
    })


@admin_required
@require_POST
def admin_exercise_review_view(request, answer_id):
    from apps.courses.models import ChapterExerciseAnswer
    answer = get_object_or_404(ChapterExerciseAnswer, id=answer_id)
    status = request.POST.get('status')
    if status not in (ChapterExerciseAnswer.Status.REVIEWED, ChapterExerciseAnswer.Status.REVISION):
        messages.error(request, "Holat noto'g'ri tanlangan.")
    else:
        answer.status = status
        answer.teacher_comment = request.POST.get('teacher_comment', '').strip()[:5000]
        answer.reviewed_by = request.user
        answer.reviewed_at = timezone.now()
        answer.save()
        messages.success(request, f"{answer.user.full_name or answer.user.phone} javobi baholandi.")
    return redirect(f"{reverse('admin_panel:exercises_list')}?holat={request.POST.get('return_status', 'submitted')}")


# -------------------------------------------------------------
# HOLATNI TEZ ALMASHTIRISH (Nashr qilish / Qoralamaga qaytarish)
# -------------------------------------------------------------
_STATUS_KINDS = {
    'lab': (LabTask, "Laboratoriya mashqi"),
    'assignment': (Assignment, "Topshiriq"),
    'book': (Book, "Kitob"),
    'chapter': (Chapter, "Bob"),
    'material': (Material, "Material"),
    'path': (LearningPath, "O'quv yo'li"),
}


@admin_required
@require_POST
def admin_toggle_status_view(request, kind, pk):
    """Ro'yxatlardagi «Nashr qilish» / «Qoralamaga» tugmasi.
    Lab va topshiriqlar nashrdan oldin to'liqligi tekshiriladi (etalon testlardan o'tishi shart)."""
    if kind not in _STATUS_KINDS:
        return redirect('admin_panel:dashboard')
    model, label = _STATUS_KINDS[kind]
    obj = get_object_or_404(model, pk=pk)
    target = request.POST.get('status', '')
    target = target if target in ContentStatus.values else None
    title = getattr(obj, 'title', str(obj))
    if target is None:
        messages.error(request, "Noto'g'ri holat.")
    elif target == ContentStatus.PUBLISHED:
        problems = []
        if kind == 'lab':
            problems, _ = _lab_all_problems(obj)
        elif kind == 'assignment':
            problems, _ = _asg_publish_problems(obj)
        if problems:
            messages.warning(request, f"«{title}» NASHR QILINMADI. Avval quyidagilarni tuzating:")
            for p in problems:
                messages.warning(request, p)
        else:
            obj.status = ContentStatus.PUBLISHED
            obj.save(update_fields=['status'])
            messages.success(request, f"{label} «{title}» nashr qilindi — endi talabalarga ko'rinadi.")
            parent_book = getattr(obj, 'book', None) if kind in ('chapter', 'material') else None
            if parent_book is not None and parent_book.status != ContentStatus.PUBLISHED:
                messages.info(request, f"Diqqat: «{parent_book.title}» kitobi hali nashr qilinmagan — "
                                       f"u nashr qilinmaguncha talabalar buni ko'rmaydi.")
    else:
        obj.status = target
        obj.save(update_fields=['status'])
        verb = 'qoralamaga qaytarildi' if target == ContentStatus.DRAFT else 'arxivlandi'
        messages.info(request, f"{label} «{title}» {verb} — talabalarga ko'rinmaydi.")

    nxt = request.POST.get('next') or request.META.get('HTTP_REFERER', '')
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return redirect(nxt)
    return redirect('admin_panel:dashboard')
