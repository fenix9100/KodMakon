import json
from functools import wraps
from django.shortcuts import render, get_object_or_404, redirect
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.utils.text import slugify
from django.utils import timezone
from django.db.models import Count, Q

from apps.accounts.models import User
from apps.courses.models import (
    Section, Course, Book, Chapter, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, AssignmentType, SubmissionFormat
)
from apps.laboratory.models import LabTask, LabLanguage, TaskTestCase
from apps.results.models import Submission, UserTaskProgress


def admin_required(view_func):
    """
    Faqat administrator va xodimlar uchun kirish nazoratchisi.
    Oddiy talaba kirmoqchi bo'lsa server PermissionDenied (HTTP 403 Forbidden) chiqaradi.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/kirish/?kerak=1&keyin={request.path}")
        if request.user.role != User.Role.ADMIN and not request.user.is_staff and not request.user.is_superuser:
            raise PermissionDenied("Sizda boshqaruv paneliga kirish huquqi yo'q. Ushbu sahifa faqat platforma ma'murlari uchun mo'ljallangan.")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


# -------------------------------------------------------------
# 1. BOSHQARUV MARKAZI (Dashboard)
# -------------------------------------------------------------
@admin_required
def admin_dashboard_view(request):
    total_books = Book.objects.count()
    published_books = Book.objects.filter(status=ContentStatus.PUBLISHED).count()
    draft_books = Book.objects.filter(status=ContentStatus.DRAFT).count()

    total_chapters = Chapter.objects.count()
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

    context = {
        'total_books': total_books,
        'published_books': published_books,
        'draft_books': draft_books,
        'total_chapters': total_chapters,
        'total_labs': total_labs,
        'published_labs': published_labs,
        'draft_labs': draft_labs,
        'total_assignments': total_assignments,
        'published_assignments': published_assignments,
        'total_students': total_students,
        'total_submissions': total_submissions,
        'recent_submissions': recent_submissions,
    }
    return render(request, 'admin_panel/dashboard.html', context)


# -------------------------------------------------------------
# 2. KITOBLAR BOSHQARUVI (Books)
# -------------------------------------------------------------
@admin_required
def admin_books_list_view(request):
    books = Book.objects.select_related('section').prefetch_related('chapters').order_by('order', 'title')
    return render(request, 'admin_panel/books_list.html', {'books': books})


@admin_required
def admin_book_create_view(request):
    sections = Section.objects.all().order_by('name')
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        slug = request.POST.get('slug', '').strip() or slugify(title)
        section_id = request.POST.get('section')
        description = request.POST.get('description', '').strip()
        status = request.POST.get('status', ContentStatus.PUBLISHED)
        is_public_free = 'is_public_free' in request.POST
        badge_label = request.POST.get('badge_label', '').strip()

        if not title:
            messages.error(request, "Kitob sarlavhasi kiritilishi shart.")
        elif not section_id or not Section.objects.filter(id=section_id).exists():
            messages.error(request, "Bo'lim (kategoriya) tanlanishi shart.")
        elif Book.objects.filter(slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatori (slug) allaqachon mavjud. Iltimos, boshqa slug tanlang.")
        else:
            section = Section.objects.get(id=section_id)
            book = Book.objects.create(
                title=title,
                slug=slug,
                section=section,
                description=description,
                status=status,
                is_public_free=is_public_free,
                badge_label=badge_label
            )
            messages.success(request, f"«{book.title}» kitobi muvaffaqiyatli yaratildi.")
            return redirect('admin_panel:books_list')

    return render(request, 'admin_panel/book_form.html', {'sections': sections, 'is_edit': False})


@admin_required
def admin_book_edit_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    sections = Section.objects.all().order_by('name')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        new_slug = request.POST.get('slug', '').strip() or slugify(title)
        section_id = request.POST.get('section')

        if not title:
            messages.error(request, "Kitob sarlavhasi kiritilishi shart.")
        elif not section_id or not Section.objects.filter(id=section_id).exists():
            messages.error(request, "Bo'lim (kategoriya) tanlanishi shart.")
        elif Book.objects.filter(slug=new_slug).exclude(id=book.id).exists():
            messages.error(request, f"«{new_slug}» identifikatori (slug) boshqa kitobda ishlatilgan.")
        else:
            book.title = title
            book.slug = new_slug
            book.section = Section.objects.get(id=section_id)
            book.description = request.POST.get('description', '').strip()
            book.status = request.POST.get('status', ContentStatus.PUBLISHED)
            book.is_public_free = 'is_public_free' in request.POST
            book.badge_label = request.POST.get('badge_label', '').strip()
            book.save()

            messages.success(request, f"«{book.title}» kitobi ma'lumotlari yangilandi.")
            return redirect('admin_panel:books_list')

    return render(request, 'admin_panel/book_form.html', {'book': book, 'sections': sections, 'is_edit': True})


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

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        slug = request.POST.get('slug', '').strip() or slugify(title)
        try:
            chapter_number = int(request.POST.get('chapter_number', 1) or 1)
        except (ValueError, TypeError):
            chapter_number = 1
        try:
            order = int(request.POST.get('order', chapter_number) or chapter_number)
        except (ValueError, TypeError):
            order = chapter_number

        content = request.POST.get('content', '').strip()
        summary = request.POST.get('summary', '').strip()
        student_work = request.POST.get('student_work', '').strip()
        status = request.POST.get('status', ContentStatus.PUBLISHED)
        is_free_preview = 'is_free_preview' in request.POST

        if not title:
            messages.error(request, "Bob nomi kiritilishi shart.")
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

    next_number = book.chapters.count() + 1
    return render(request, 'admin_panel/chapter_form.html', {'book': book, 'next_number': next_number, 'is_edit': False})


@admin_required
def admin_chapter_edit_view(request, book_slug, chapter_slug):
    book = get_object_or_404(Book, slug=book_slug)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug)

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        new_slug = request.POST.get('slug', '').strip() or slugify(title)
        try:
            chapter_number = int(request.POST.get('chapter_number', chapter.chapter_number) or chapter.chapter_number)
        except (ValueError, TypeError):
            chapter_number = chapter.chapter_number
        try:
            order = int(request.POST.get('order', chapter.order) or chapter.order)
        except (ValueError, TypeError):
            order = chapter.order

        content = request.POST.get('content', '').strip()
        summary = request.POST.get('summary', '').strip()
        student_work = request.POST.get('student_work', '').strip()
        status = request.POST.get('status', ContentStatus.PUBLISHED)
        is_free_preview = 'is_free_preview' in request.POST

        if not title:
            messages.error(request, "Bob nomi kiritilishi shart.")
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


# -------------------------------------------------------------
# 4. LABORATORIYA MASHG'ULOTLARI (Lab Tasks)
# -------------------------------------------------------------
@admin_required
def admin_lab_list_view(request):
    tasks = LabTask.objects.select_related('language', 'section').prefetch_related('test_cases').order_by('order', 'id')
    return render(request, 'admin_panel/lab_list.html', {'tasks': tasks})


@admin_required
def admin_lab_create_view(request):
    languages = LabLanguage.objects.all().order_by('name')
    sections = Section.objects.all().order_by('name')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        slug = request.POST.get('slug', '').strip() or slugify(title)
        lang_id = request.POST.get('language')
        section_id = request.POST.get('section')
        difficulty = request.POST.get('difficulty', LabTask.Difficulty.EASY)
        task_format = request.POST.get('task_format', LabTask.Format.CODE_WRITING)
        try:
            xp_reward = int(request.POST.get('xp_reward', 10) or 10)
        except (ValueError, TypeError):
            xp_reward = 10
        description = request.POST.get('description', '').strip()
        starter_code = request.POST.get('starter_code', '').strip()
        sample_solution = request.POST.get('sample_solution', '').strip()
        status = request.POST.get('status', ContentStatus.PUBLISHED)

        # Test keyslar
        stdin_1 = request.POST.get('stdin_1', '')
        stdout_1 = request.POST.get('stdout_1', '').strip()
        stdin_2 = request.POST.get('stdin_2', '')
        stdout_2 = request.POST.get('stdout_2', '').strip()

        if not title or not lang_id or not description:
            messages.error(request, "Mashq nomi, dasturlash tili va sharti to'ldirilishi shart.")
        elif LabTask.objects.filter(slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatorli laboratoriya mashqi allaqachon mavjud.")
        else:
            lang = get_object_or_404(LabLanguage, id=lang_id)
            sec = Section.objects.filter(id=section_id).first() if section_id else None

            task = LabTask.objects.create(
                title=title,
                slug=slug,
                language=lang,
                section=sec,
                difficulty=difficulty,
                task_format=task_format,
                xp_reward=xp_reward,
                description=description,
                starter_code=starter_code,
                sample_solution=sample_solution,
                status=status
            )

            # Test keyslarni yaratish
            if stdout_1:
                TaskTestCase.objects.create(task=task, stdin=stdin_1, expected_output=stdout_1, is_hidden=False, order=1)
            if stdout_2:
                TaskTestCase.objects.create(task=task, stdin=stdin_2, expected_output=stdout_2, is_hidden=True, order=2)

            messages.success(request, f"«{task.title}» laboratoriya mashqi muvaffaqiyatli yaratildi va nashr qilindi.")
            return redirect('admin_panel:lab_list')

    return render(request, 'admin_panel/lab_form.html', {'languages': languages, 'sections': sections, 'is_edit': False})


@admin_required
def admin_lab_edit_view(request, slug):
    task = get_object_or_404(LabTask, slug=slug)
    languages = LabLanguage.objects.all().order_by('name')
    sections = Section.objects.all().order_by('name')
    test_cases = task.test_cases.all().order_by('order', 'id')

    if request.method == 'POST':
        new_title = request.POST.get('title', '').strip()
        new_slug = request.POST.get('slug', '').strip() or slugify(new_title)
        lang_id = request.POST.get('language')
        section_id = request.POST.get('section')
        try:
            xp_reward = int(request.POST.get('xp_reward', task.xp_reward) or task.xp_reward)
        except (ValueError, TypeError):
            xp_reward = task.xp_reward

        if not new_title:
            messages.error(request, "Mashq nomi kiritilishi shart.")
        elif LabTask.objects.filter(slug=new_slug).exclude(id=task.id).exists():
            messages.error(request, f"«{new_slug}» identifikatorli boshqa mashq allaqachon mavjud.")
        else:
            task.title = new_title
            task.slug = new_slug
            task.language = get_object_or_404(LabLanguage, id=lang_id)
            task.section = Section.objects.filter(id=section_id).first() if section_id else None
            task.difficulty = request.POST.get('difficulty', task.difficulty)
            task.task_format = request.POST.get('task_format', task.task_format)
            task.xp_reward = xp_reward
            task.description = request.POST.get('description', '').strip()
            task.starter_code = request.POST.get('starter_code', '').strip()
            task.sample_solution = request.POST.get('sample_solution', '').strip()
            task.status = request.POST.get('status', ContentStatus.PUBLISHED)
            task.save()

            # Yangi test qo'shish (agar kiritilgan bo'lsa)
            new_stdin = request.POST.get('new_stdin', '')
            new_stdout = request.POST.get('new_stdout', '').strip()
            if new_stdout:
                is_hidden = 'new_is_hidden' in request.POST
                TaskTestCase.objects.create(
                    task=task,
                    stdin=new_stdin,
                    expected_output=new_stdout,
                    is_hidden=is_hidden,
                    order=task.test_cases.count() + 1
                )

            messages.success(request, f"«{task.title}» laboratoriya mashqi yangilandi.")
            return redirect('admin_panel:lab_list')

    return render(request, 'admin_panel/lab_form.html', {
        'task': task, 'languages': languages, 'sections': sections, 'test_cases': test_cases, 'is_edit': True
    })


# -------------------------------------------------------------
# 5. VAZIFALAR VA SINOVLAR (Assignments)
# -------------------------------------------------------------
@admin_required
def admin_assignments_list_view(request):
    assignments = Assignment.objects.select_related('course', 'section', 'language').prefetch_related('questions').order_by('order', 'id')
    return render(request, 'admin_panel/assignments_list.html', {'assignments': assignments})


@admin_required
def admin_assignment_create_view(request):
    courses = Course.objects.all().order_by('title')
    sections = Section.objects.all().order_by('name')
    languages = LabLanguage.objects.all().order_by('name')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        slug = request.POST.get('slug', '').strip() or slugify(title)
        assignment_type = request.POST.get('assignment_type', AssignmentType.HOMEWORK)
        submission_format = request.POST.get('submission_format', SubmissionFormat.QUIZ)
        course_id = request.POST.get('course')
        section_id = request.POST.get('section')
        language_id = request.POST.get('language')
        description = request.POST.get('description', '').strip()
        sample_input = request.POST.get('sample_input', '').strip()
        sample_output = request.POST.get('sample_output', '').strip()
        expected_output = request.POST.get('expected_output', '').strip()
        starter_code = request.POST.get('starter_code', '').strip()
        try:
            xp_reward = int(request.POST.get('xp_reward', 60) or 60)
        except (ValueError, TypeError):
            xp_reward = 60
        status = request.POST.get('status', ContentStatus.PUBLISHED)

        if not title or not description:
            messages.error(request, "Sarlavha va topshiriq sharti to'ldirilishi shart.")
        elif Assignment.objects.filter(slug=slug).exists():
            messages.error(request, f"«{slug}» identifikatorli topshiriq allaqachon mavjud.")
        else:
            course = Course.objects.filter(id=course_id).first() if course_id else None
            section = Section.objects.filter(id=section_id).first() if section_id else None
            language = LabLanguage.objects.filter(id=language_id).first() if language_id else None

            asg = Assignment.objects.create(
                title=title,
                slug=slug,
                assignment_type=assignment_type,
                submission_format=submission_format,
                course=course,
                section=section,
                language=language,
                description=description,
                sample_input=sample_input,
                sample_output=sample_output,
                expected_output=expected_output,
                starter_code=starter_code,
                xp_reward=xp_reward,
                status=status
            )

            # Agar test bo'lsa va 1-savol kiritilgan bo'lsa
            q_text = request.POST.get('q_text', '').strip()
            if submission_format == SubmissionFormat.QUIZ and q_text:
                AssignmentQuestion.objects.create(
                    assignment=asg,
                    question_text=q_text,
                    choice_a=request.POST.get('choice_a', 'A').strip(),
                    choice_b=request.POST.get('choice_b', 'B').strip(),
                    choice_c=request.POST.get('choice_c', '').strip(),
                    choice_d=request.POST.get('choice_d', '').strip(),
                    correct_choice=request.POST.get('correct_choice', 'A').strip(),
                    explanation=request.POST.get('explanation', '').strip(),
                    order=1
                )

            messages.success(request, f"«{asg.title}» muvaffaqiyatli yaratildi.")
            return redirect('admin_panel:assignments_list')

    return render(request, 'admin_panel/assignment_form.html', {
        'courses': courses, 'sections': sections, 'languages': languages, 'is_edit': False
    })


@admin_required
def admin_assignment_edit_view(request, slug):
    asg = get_object_or_404(Assignment, slug=slug)
    courses = Course.objects.all().order_by('title')
    sections = Section.objects.all().order_by('name')
    languages = LabLanguage.objects.all().order_by('name')
    questions = asg.questions.all().order_by('order', 'id')

    if request.method == 'POST':
        new_title = request.POST.get('title', '').strip()
        new_slug = request.POST.get('slug', '').strip() or slugify(new_title)
        asg.assignment_type = request.POST.get('assignment_type', asg.assignment_type)
        asg.submission_format = request.POST.get('submission_format', asg.submission_format)
        course_id = request.POST.get('course')
        section_id = request.POST.get('section')
        language_id = request.POST.get('language')
        try:
            xp_reward = int(request.POST.get('xp_reward', asg.xp_reward) or asg.xp_reward)
        except (ValueError, TypeError):
            xp_reward = asg.xp_reward

        if not new_title:
            messages.error(request, "Sarlavha kiritilishi shart.")
        elif Assignment.objects.filter(slug=new_slug).exclude(id=asg.id).exists():
            messages.error(request, f"«{new_slug}» identifikatorli boshqa topshiriq mavjud.")
        else:
            asg.title = new_title
            asg.slug = new_slug
            asg.course = Course.objects.filter(id=course_id).first() if course_id else None
            asg.section = Section.objects.filter(id=section_id).first() if section_id else None
            asg.language = LabLanguage.objects.filter(id=language_id).first() if language_id else None
            asg.description = request.POST.get('description', '').strip()
            asg.sample_input = request.POST.get('sample_input', '').strip()
            asg.sample_output = request.POST.get('sample_output', '').strip()
            asg.expected_output = request.POST.get('expected_output', '').strip()
            asg.starter_code = request.POST.get('starter_code', '').strip()
            asg.xp_reward = xp_reward
            asg.status = request.POST.get('status', ContentStatus.PUBLISHED)
            asg.save()

            # Yangi test savoli qo'shish
            q_text = request.POST.get('new_q_text', '').strip()
            if asg.submission_format == SubmissionFormat.QUIZ and q_text:
                AssignmentQuestion.objects.create(
                    assignment=asg,
                    question_text=q_text,
                    choice_a=request.POST.get('new_choice_a', 'A').strip(),
                    choice_b=request.POST.get('new_choice_b', 'B').strip(),
                    choice_c=request.POST.get('new_choice_c', '').strip(),
                    choice_d=request.POST.get('new_choice_d', '').strip(),
                    correct_choice=request.POST.get('new_correct_choice', 'A').strip(),
                    explanation=request.POST.get('new_explanation', '').strip(),
                    order=asg.questions.count() + 1
                )

            messages.success(request, f"«{asg.title}» muvaffaqiyatli yangilandi.")
            return redirect('admin_panel:assignments_list')

    return render(request, 'admin_panel/assignment_form.html', {
        'asg': asg, 'courses': courses, 'sections': sections, 'languages': languages, 'questions': questions, 'is_edit': True
    })


# -------------------------------------------------------------
# 6. TALABALAR TOPSHIRIQLARI (Submissions Audit)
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
