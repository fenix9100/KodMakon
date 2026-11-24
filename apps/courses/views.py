import json
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import JsonResponse, HttpResponseBadRequest
from django.db.models import Q, Prefetch
from django.utils import timezone
from django.contrib import messages
from .models import (
    Section, Course, Book, Chapter, LearningPath, UserChapterProgress, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, AssignmentType, SubmissionFormat
)
from apps.laboratory.models import LabTask, LabLanguage
from apps.accounts.models import DailyActivity, Badge, UserBadge
from apps.sandbox.runner import run_python_code, run_cpp_code, run_java_code, run_go_code, run_sql_query, normalize_text

def catalog_view(request):
    """
    Kitoblar katalogi. Mehmonlarga ham to'liq ochiq.
    Faqat nashr qilingan (PUBLISHED) kitoblar va bo'limlarni ko'rsatadi.
    """
    published_books = Book.objects.filter(status=ContentStatus.PUBLISHED).order_by('order', 'title')
    sections = Section.objects.filter(is_active=True).prefetch_related(
        Prefetch('books', queryset=published_books)
    ).order_by('order', 'name')
    
    total_books = Book.objects.filter(status=ContentStatus.PUBLISHED).count()
    total_chapters = Chapter.objects.filter(status=ContentStatus.PUBLISHED).count()

    context = {
        'sections': sections,
        'total_books': total_books,
        'total_chapters': total_chapters,
    }
    return render(request, 'courses/catalog.html', context)


def chapter_read_view(request, book_slug, chapter_slug):
    """
    Bob o'qish sahifasi.
    Ochiq kitoblar/boblar mehmonga ham ko'rinadi.
    Yopiq kitoblar esa login talab qiladi.
    """
    book = get_object_or_404(Book, slug=book_slug, status=ContentStatus.PUBLISHED)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug, status=ContentStatus.PUBLISHED)

    # Kirish ruxsatini tekshirish
    if not book.is_public_free and not chapter.is_free_preview and not request.user.is_authenticated:
        return redirect(f"/kirish/?kerak=1&keyin={request.path}")

    # Agar talaba kirgan bo'lsa, o'qish progressini saqlash
    if request.user.is_authenticated:
        user = request.user
        progress, created = UserChapterProgress.objects.get_or_create(
            user=user,
            chapter=chapter,
            defaults={'is_completed': True, 'reading_seconds': 120}
        )
        if not created:
            now = timezone.now()
            time_diff = (now - progress.last_read_at).total_seconds() if progress.last_read_at else 0
            if time_diff >= 60:
                progress.is_completed = True
                progress.reading_seconds += 60
                progress.save(update_fields=['is_completed', 'reading_seconds', 'last_read_at'])
        else:
            # Faqat yangi bob ochilganda kunlik o'qilgan boblar sonini 1 ga oshirish
            today = timezone.now().date()
            daily, _ = DailyActivity.objects.get_or_create(user=user, date=today)
            daily.chapters_read += 1
            daily.minutes_spent += 3
            daily.save(update_fields=['chapters_read', 'minutes_spent'])

        # Nishonlarni tekshirish (1-bob, 10-bob, butun kitob)
        total_read = UserChapterProgress.objects.filter(user=user, is_completed=True).count()
        _check_reading_badge(user, 'first_step', total_read, 1)
        _check_reading_badge(user, 'ten_chapters', total_read, 10)

    # Next / Previous chapters
    all_chapters = list(book.chapters.filter(status=ContentStatus.PUBLISHED).order_by('order', 'chapter_number'))
    curr_idx = -1
    for i, ch in enumerate(all_chapters):
        if ch.id == chapter.id:
            curr_idx = i
            break

    prev_chapter = all_chapters[curr_idx - 1] if curr_idx > 0 else None
    next_chapter = all_chapters[curr_idx + 1] if (curr_idx != -1 and curr_idx < len(all_chapters) - 1) else None

    # Bog'liq laboratoriya mashqi
    related_lab = LabTask.objects.filter(chapter=chapter, status=ContentStatus.PUBLISHED).first()

    context = {
        'book': book,
        'chapter': chapter,
        'all_chapters': all_chapters,
        'prev_chapter': prev_chapter,
        'next_chapter': next_chapter,
        'related_lab': related_lab,
    }
    return render(request, 'courses/chapter_read.html', context)


def _check_reading_badge(user, badge_slug, current_count, target_count):
    try:
        badge = Badge.objects.filter(slug=badge_slug).first()
        if badge:
            ub, _ = UserBadge.objects.get_or_create(user=user, badge=badge)
            ub.current_progress = current_count
            if current_count >= target_count and not ub.is_unlocked:
                ub.is_unlocked = True
                ub.unlocked_at = timezone.now()
            ub.save()
    except Exception:
        pass


def learning_paths_view(request):
    """O'quv yo'llari sahifasi"""
    paths = LearningPath.objects.filter(is_active=True).prefetch_related('items__book').order_by('order')
    return render(request, 'courses/paths.html', {'paths': paths})


def search_view(request):
    """Kitoblar, boblar va laboratoriya masalalari bo'yicha global qidiruv"""
    q = request.GET.get('q', '').strip()
    chapters = []
    books = []
    labs = []

    if q:
        chapters = Chapter.objects.filter(
            Q(title__icontains=q) | Q(content__icontains=q) | Q(summary__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('book')[:15]

        books = Book.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q),
            status=ContentStatus.PUBLISHED
        )[:8]

        labs = LabTask.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('language')[:10]

    context = {
        'q': q,
        'chapters': chapters,
        'books': books,
        'labs': labs,
    }
    return render(request, 'courses/search.html', context)


def ensure_default_assignments():
    """Baza bo'sh bo'lsa (yoki test muhitida) standart vazifalar va sinovlarni kiritish"""
    if Assignment.objects.exists():
        return

    sec = Section.objects.first()
    py_lang = LabLanguage.objects.filter(code='python').first()

    # 1. Standart Uy vazifalari
    asg1 = Assignment.objects.create(
        slug='uv-01',
        title="1-uy vazifasi: Python asoslari va mantiqiy operatorlar",
        assignment_type=AssignmentType.HOMEWORK,
        submission_format=SubmissionFormat.QUIZ,
        section=sec,
        xp_reward=60,
        description="Python sintaksisi, o'zgaruvchilar, if-else shart operatorlari va mantiqiy amallar bo'yicha test sinovi.",
        status=ContentStatus.PUBLISHED,
        order=1
    )
    AssignmentQuestion.objects.create(
        assignment=asg1,
        question_text="Python'da qaysi kalit so'z shart tekshirishda ishlatiladi?",
        choice_a="if", choice_b="check", choice_c="condition", choice_d="case",
        correct_choice="A", explanation="Python'da shart tekshirish if, elif va else bilan bajariladi.", order=1
    )
    AssignmentQuestion.objects.create(
        assignment=asg1,
        question_text="10 // 3 amali qanday natija beradi?",
        choice_a="3.33", choice_b="3", choice_c="1", choice_d="4",
        correct_choice="B", explanation="// butun qismini oluvchi bo'lish amalidir.", order=2
    )

    asg2 = Assignment.objects.create(
        slug='uv-02',
        title="2-uy vazifasi: Ma'lumot tuzilmalari: List, Tuple va Dict",
        assignment_type=AssignmentType.HOMEWORK,
        submission_format=SubmissionFormat.QUIZ,
        section=sec,
        xp_reward=60,
        description="Ro'yxatlar (list), kortejlar (tuple) va lug'atlar (dict) ustida amallar.",
        status=ContentStatus.PUBLISHED,
        order=2
    )
    AssignmentQuestion.objects.create(
        assignment=asg2,
        question_text="Qaysi ma'lumot turi o'zgarmas (immutable) hisoblanadi?",
        choice_a="list", choice_b="dict", choice_c="tuple", choice_d="set",
        correct_choice="C", explanation="Tuple elementlari yaratilgandan so'ng o'zgartirilmaydi.", order=1
    )

    # 2. Standart Kodli vazifa
    Assignment.objects.create(
        slug='uv-kod-vazifasi',
        title="3-uy vazifasi: Funksiyalar va Fibonachchi (Kodli amaliyot)",
        assignment_type=AssignmentType.HOMEWORK,
        submission_format=SubmissionFormat.CODE,
        section=sec,
        language=py_lang,
        xp_reward=80,
        description="Stdin orqali n butun soni beriladi. Fibonachchi ketma-ketligining n-hadini hisoblang va stdout'ga chiqaring.",
        sample_input="6",
        sample_output="8",
        expected_output="8",
        starter_code="# Funksiyani yozing va n-hadni chiqaring\n",
        status=ContentStatus.PUBLISHED,
        order=3
    )

    # 3. Standart Sinovlar
    asg_sinov = Assignment.objects.create(
        slug='data-analytics',
        title="Data Analytics Yakuniy Sinovi (Capstone)",
        assignment_type=AssignmentType.ASSESSMENT,
        submission_format=SubmissionFormat.QUIZ,
        section=sec,
        xp_reward=150,
        duration_minutes=90,
        description="SQL, Pandas va vizualizatsiya bo'yicha kompleks yakuniy test va amaliy topshiriq.",
        status=ContentStatus.PUBLISHED,
        order=4
    )
    AssignmentQuestion.objects.create(
        assignment=asg_sinov,
        question_text="SQL'da qatorlarni guruhlash uchun qaysi ifoda ishlatiladi?",
        choice_a="ORDER BY", choice_b="GROUP BY", choice_c="FILTER BY", choice_d="PARTITION",
        correct_choice="B", explanation="GROUP BY yozuvlarni agregatsiyalash uchun guruhlaydi.", order=1
    )


def homework_list_view(request):
    """
    Vazifalar va Sinovlar yagona bo'limi (/vazifa).
    Har bir topshiriqda uning turi ('Vazifa' yoki 'Sinov') hamda formati ('Kod' yoki 'Test') ko'rinadi.
    """
    ensure_default_assignments()
    user = request.user
    tur_filter = request.GET.get('tur', '').strip()  # 'homework' or 'assessment'
    format_filter = request.GET.get('format', '').strip()  # 'code' or 'quiz'
    q = request.GET.get('q', '').strip()

    assignments = Assignment.objects.filter(status=ContentStatus.PUBLISHED).select_related(
        'course', 'section', 'language'
    ).prefetch_related('questions')

    if tur_filter:
        assignments = assignments.filter(assignment_type=tur_filter)
    if format_filter:
        assignments = assignments.filter(submission_format=format_filter)
    if q:
        assignments = assignments.filter(Q(title__icontains=q) | Q(description__icontains=q))

    # Talaba topshirgan ishlari
    user_submissions = {}
    if user.is_authenticated:
        subs = AssignmentSubmission.objects.filter(user=user).select_related('assignment')
        for s in subs:
            if s.assignment_id not in user_submissions or s.score > user_submissions[s.assignment_id].score:
                user_submissions[s.assignment_id] = s

    # Jami hisob-kitoblar
    all_published = Assignment.objects.filter(status=ContentStatus.PUBLISHED)
    total_count = all_published.count()
    homework_count = all_published.filter(assignment_type=AssignmentType.HOMEWORK).count()
    assessment_count = all_published.filter(assignment_type=AssignmentType.ASSESSMENT).count()

    context = {
        'assignments': assignments,
        'user_submissions': user_submissions,
        'total_count': total_count,
        'homework_count': homework_count,
        'assessment_count': assessment_count,
        'current_tur': tur_filter,
        'current_format': format_filter,
        'q': q,
    }
    return render(request, 'courses/homework.html', context)


def assessments_view(request):
    """
    Eski /sinov/ havolasini ochgan talaba to'g'ridan-to'g'ri mos Sinov materialiga o'tadi.
    Barcha materiallar, savollar va natijalar to'liq saqlangan.
    """
    request.GET = request.GET.copy()
    request.GET['tur'] = 'assessment'
    return homework_list_view(request)


def assessment_redirect_detail(request, slug):
    """Eski /sinov/<slug>/ manzilini yangi /vazifa/<slug>/ ga yo'naltirish"""
    return redirect('courses:assignment_detail', slug=slug)


@ensure_csrf_cookie
def assignment_detail_view(request, slug):
    """
    Vazifa yoki Sinovning interaktiv sahifasi.
    - Agar submission_format == 'code': Kod muharriri, kiritish maydoni, Run va Submit.
    - Agar submission_format == 'quiz': Savol-javob / test variantlari, Submit va avtomatik baho.
    """
    assignment = get_object_or_404(Assignment, slug=slug, status=ContentStatus.PUBLISHED)
    user = request.user

    last_submission = None
    if user.is_authenticated:
        last_submission = AssignmentSubmission.objects.filter(
            user=user, assignment=assignment
        ).order_by('-submitted_at').first()

    questions = assignment.questions.all().order_by('order', 'id')
    user_answers = {}
    if last_submission and last_submission.answers_json:
        try:
            user_answers = json.loads(last_submission.answers_json)
        except Exception:
            user_answers = {}

    # Kodli vazifa uchun: avval topshirilgan kod yoki bo'sh muharrir
    current_code = last_submission.code if last_submission else ""

    context = {
        'assignment': assignment,
        'questions': questions,
        'last_submission': last_submission,
        'user_answers': user_answers,
        'current_code': current_code,
        'is_code': assignment.submission_format == SubmissionFormat.CODE,
        'is_quiz': assignment.submission_format == SubmissionFormat.QUIZ,
    }
    return render(request, 'courses/assignment_detail.html', context)


@login_required
def assignment_submit_api(request, slug):
    """
    Vazifa yoki Sinovni topshirish / tekshirish API.
    POST /vazifa/<slug>/bajarish/
    """
    if request.method != 'POST':
        return HttpResponseBadRequest("Faqat POST so'rovi qabul qilinadi.")

    assignment = get_object_or_404(Assignment, slug=slug, status=ContentStatus.PUBLISHED)
    user = request.user

    # 1. QUIZ (Savol-javob / Test) topshirilishi
    if assignment.submission_format == SubmissionFormat.QUIZ:
        questions = list(assignment.questions.all())
        total_q = len(questions)
        if total_q == 0:
            return JsonResponse({'ok': False, 'error': "Ushbu sinovda hali savollar mavjud emas."}, status=400)

        answers = {}
        correct_count = 0

        # Form data yoki JSON
        if request.content_type == 'application/json':
            body = json.loads(request.body)
            raw_answers = body.get('answers', {})
        else:
            raw_answers = {k.replace('q_', ''): v for k, v in request.POST.items() if k.startswith('q_')}

        for q in questions:
            user_choice = raw_answers.get(str(q.id), '').strip().upper()
            is_correct = (user_choice == q.correct_choice.upper())
            if is_correct:
                correct_count += 1
            answers[str(q.id)] = {
                'choice': user_choice,
                'is_correct': is_correct,
                'correct_choice': q.correct_choice,
                'explanation': q.explanation
            }

        score = int((correct_count / total_q) * 100)
        is_passed = score >= 60

        # Birinchi marta o'tayotganini tekshirish (XP takroran farm qilinmasligi uchun)
        already_passed = AssignmentSubmission.objects.filter(assignment=assignment, user=user, is_passed=True).exists()

        sub = AssignmentSubmission.objects.create(
            assignment=assignment,
            user=user,
            answers_json=json.dumps(answers),
            score=score,
            max_score=100,
            is_passed=is_passed,
            feedback=f"{total_q} ta savoldan {correct_count} tasiga to'g'ri javob berildi ({score}%)."
        )

        if is_passed and not already_passed:
            user.xp += assignment.xp_reward
            user.save(update_fields=['xp'])

        if request.content_type == 'application/json':
            return JsonResponse({
                'ok': True,
                'score': score,
                'is_passed': is_passed,
                'correct_count': correct_count,
                'total_count': total_q,
                'answers': answers,
                'feedback': sub.feedback
            })
        else:
            messages.success(request, f"Sinov natijangiz: {score}% ({sub.feedback})")
            return redirect('courses:assignment_detail', slug=slug)

    # 2. CODE (Dasturlash kodi) topshirilishi
    elif assignment.submission_format == SubmissionFormat.CODE:
        try:
            if request.content_type == 'application/json':
                body = json.loads(request.body)
                code = body.get('code', '')
                action = body.get('action', 'submit')
                custom_stdin = body.get('custom_stdin', '')
            else:
                code = request.POST.get('code', '')
                action = request.POST.get('action', 'submit')
                custom_stdin = request.POST.get('custom_stdin', '')
        except Exception as e:
            return JsonResponse({'ok': False, 'error': f"Noto'g'ri format: {str(e)}"}, status=400)

        if not code.strip():
            return JsonResponse({'ok': False, 'error': "Kod bo'sh bo'lishi mumkin emas."}, status=400)

        lang_code = assignment.language.code.lower() if assignment.language else 'python'
        stdin_to_use = custom_stdin if (action == 'run' and custom_stdin) else assignment.sample_input

        # Ijro muhitida yurgazish
        if lang_code == 'python':
            exec_res = run_python_code(code, stdin_data=stdin_to_use)
        elif lang_code == 'cpp':
            exec_res = run_cpp_code(code, stdin_data=stdin_to_use)
        elif lang_code == 'java':
            exec_res = run_java_code(code, stdin_data=stdin_to_use)
        elif lang_code == 'go':
            exec_res = run_go_code(code, stdin_data=stdin_to_use)
        elif lang_code == 'sql':
            exec_res = run_sql_query(code)
        else:
            return JsonResponse({
                'ok': True,
                'status': 'runtime_unavailable',
                'is_passed': False,
                'error_message': f"'{lang_code}' dasturlash tili uchun ijro muhiti o'rnatilmagan."
            })

        if action == 'run':
            return JsonResponse({
                'ok': True,
                'action': 'run',
                'status': exec_res.status,
                'stdout': exec_res.stdout,
                'stderr': exec_res.stderr,
                'compiler_output': exec_res.compiler_output,
                'table_columns': exec_res.table_columns,
                'table_rows': exec_res.table_rows,
                'error_message': exec_res.error_message
            })

        # Submit: kutilgan natija bilan solishtirish
        expected = assignment.expected_output or assignment.sample_output
        is_passed = (exec_res.status == 'accepted') and (normalize_text(exec_res.stdout) == normalize_text(expected))
        score = 100 if is_passed else 0

        already_passed = AssignmentSubmission.objects.filter(assignment=assignment, user=user, is_passed=True).exists()

        AssignmentSubmission.objects.create(
            assignment=assignment,
            user=user,
            code=code,
            score=score,
            max_score=100,
            is_passed=is_passed,
            feedback="Barcha shartlar bajarildi!" if is_passed else "Natija kutilgan javobga mos kelmadi."
        )

        if is_passed and not already_passed:
            user.xp += assignment.xp_reward
            user.save(update_fields=['xp'])

        return JsonResponse({
            'ok': True,
            'action': 'submit',
            'status': 'accepted' if is_passed else (exec_res.status if exec_res.status != 'accepted' else 'wrong_answer'),
            'is_passed': is_passed,
            'score': score,
            'stdout': exec_res.stdout,
            'stderr': exec_res.stderr,
            'compiler_output': exec_res.compiler_output,
            'table_columns': exec_res.table_columns,
            'table_rows': exec_res.table_rows,
            'error_message': exec_res.error_message
        })


def chapter_feedback_api(request, chapter_id):
    if request.method == 'POST' and request.user.is_authenticated:
        feedback = request.POST.get('feedback')
        text = request.POST.get('feedback_text', '').strip()
        UserChapterProgress.objects.filter(
            user=request.user, chapter_id=chapter_id
        ).update(feedback=feedback, feedback_text=text)
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False}, status=400)
