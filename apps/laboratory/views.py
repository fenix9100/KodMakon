import json
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.utils import timezone
from .models import LabLanguage, LabTask, TaskTestCase
from apps.courses.models import Section, ContentStatus
from apps.results.models import Submission, UserTaskProgress, SubmissionStatus
from apps.accounts.models import DailyActivity, Badge, UserBadge
from apps.sandbox.runner import execute_task_code

@login_required
def lab_list_view(request):
    """
    Laboratoriya masalalari katalogi.
    Filtrlar: Til, Qiyinlik, Format, Holat, Qidiruv.
    """
    user = request.user
    tasks = LabTask.objects.filter(status=ContentStatus.PUBLISHED).select_related('language', 'section', 'chapter__book')

    # Languages and their statuses
    languages = LabLanguage.objects.all().order_by('order', 'name')

    # User solved task IDs
    solved_task_ids = set(
        UserTaskProgress.objects.filter(user=user, is_solved=True).values_list('task_id', flat=True)
    )

    # Filtering parameters
    lang_code = request.GET.get('til', '').strip()
    difficulty = request.GET.get('qiyinlik', '').strip()
    task_format = request.GET.get('format', '').strip()
    status_filter = request.GET.get('holat', '').strip()
    q = request.GET.get('q', '').strip()

    if lang_code:
        tasks = tasks.filter(language__code=lang_code)
    if difficulty:
        tasks = tasks.filter(difficulty=difficulty)
    if task_format:
        tasks = tasks.filter(task_format=task_format)
    if q:
        tasks = tasks.filter(title__icontains=q)
    if status_filter == 'yechilgan':
        tasks = tasks.filter(id__in=solved_task_ids)
    elif status_filter == 'yechilmagan':
        tasks = tasks.exclude(id__in=solved_task_ids)

    tasks_count = tasks.count()
    total_all_tasks = LabTask.objects.filter(status=ContentStatus.PUBLISHED).count()

    context = {
        'tasks': tasks,
        'languages': languages,
        'solved_count': len(solved_task_ids),
        'total_all_tasks': total_all_tasks,
        'current_lang': lang_code,
        'current_difficulty': difficulty,
        'current_format': task_format,
        'current_status': status_filter,
        'q': q,
        'solved_task_ids': solved_task_ids,
    }
    return render(request, 'laboratory/lab_list.html', context)


@login_required
@ensure_csrf_cookie
def lab_detail_view(request, slug):
    """
    Laboratoriya masalasining interaktiv muhiti.
    CodeMirror, test keyslar, sxema ko'ruvchi va Yuritish/Yuborish panellari.
    Talaba masalani birinchi ochganda muharrir BO'SH bo'ladi.
    Agar talaba avval kod yuritgan yoki topshirgan bo'lsa, o'zining kodi qayta tiklanadi.
    """
    user = request.user
    task = get_object_or_404(LabTask, slug=slug, status=ContentStatus.PUBLISHED)
    test_cases = task.test_cases.all().order_by('order', 'id')
    visible_tests = [tc for tc in test_cases if not tc.is_hidden]

    # Talaba progressi
    progress = UserTaskProgress.objects.filter(user=user, task=task).first()
    attempts_count = progress.attempts_count if progress else 0
    is_solved = progress.is_solved if progress else False

    # Namuna yechim qoidasi: yechilgan bo'lsa yoki 3 ta urinishdan keyin ochiladi
    can_view_solution = is_solved or (attempts_count >= 3)

    # Talabaning oxirgi kodi (agar topshirgan yoki yuritgan bo'lsa). Yangi talaba uchun bo'sh ochiladi.
    last_submission = Submission.objects.filter(user=user, task=task).order_by('-submitted_at').first()
    current_code = last_submission.code if last_submission else ""

    # Next problem
    next_task = LabTask.objects.filter(
        status=ContentStatus.PUBLISHED, order__gt=task.order
    ).order_by('order').first()

    context = {
        'task': task,
        'visible_tests': visible_tests,
        'all_tests_count': test_cases.count(),
        'current_code': current_code,
        'attempts_count': attempts_count,
        'is_solved': is_solved,
        'can_view_solution': can_view_solution,
        'next_task': next_task,
        'is_sql': task.language.code == 'sql',
    }
    return render(request, 'laboratory/lab_detail.html', context)


@login_required
def lab_execute_api(request, slug):
    """
    Kod ijrosi API (Yuritish / Yuborish).
    POST /lab/<slug>/execute/
    """
    if request.method != 'POST':
        return HttpResponseBadRequest("Faqat POST so'rovi qabul qilinadi.")

    task = get_object_or_404(LabTask, slug=slug, status=ContentStatus.PUBLISHED)
    user = request.user

    try:
        if request.content_type == 'application/json':
            body = json.loads(request.body)
            code = body.get('code', '')
            action = body.get('action', 'run')
            custom_stdin = body.get('custom_stdin', '')
        else:
            code = request.POST.get('code', '')
            action = request.POST.get('action', 'run')
            custom_stdin = request.POST.get('custom_stdin', '')
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"So'rov formati noto'g'ri: {str(e)}"}, status=400)

    if not code.strip():
        return JsonResponse({'ok': False, 'error': "Kod bo'sh bo'lishi mumkin emas."}, status=400)

    is_submit = (action == 'submit')

    # Izolyatsiyalangan muhitda bajarish
    exec_result = execute_task_code(
        task=task,
        code=code,
        is_submit=is_submit,
        custom_stdin=custom_stdin
    )

    sample_solution_unlocked = False

    # Agar dasturlash tili muhiti mavjud bo'lmasa, talaba urinishi yoki bahosi kamaytirilmaydi
    if exec_result['status'] == 'runtime_unavailable':
        return JsonResponse({
            'ok': True,
            'action': action,
            'status': 'runtime_unavailable',
            'is_passed': False,
            'passed_count': 0,
            'total_count': exec_result.get('total_count', 0),
            'execution_time_ms': 0,
            'compiler_output': '',
            'stdout': '',
            'stderr': '',
            'error_message': exec_result.get('error_message') or f"'{task.language.name}' dasturlash tili uchun ijro muhiti serverda o'rnatilmagan yoki vaqtincha mavjud emas. Urinishlar soningiz va bahoyingizga ta'sir qilmadi.",
            'table_columns': [],
            'table_rows': [],
            'details': [],
            'sample_solution_unlocked': False,
            'sample_solution': None,
        })

    # Agar "Yuborish" (Submit) bo'lsa, rasmiy baholash va progress yoziladi
    if is_submit:
        submission = Submission.objects.create(
            user=user,
            task=task,
            code=code,
            status=exec_result['status'],
            is_passed=exec_result['is_passed'],
            compiler_output=exec_result.get('compiler_output', ''),
            stdout=exec_result.get('stdout', ''),
            stderr=exec_result.get('stderr', ''),
            execution_time_ms=exec_result.get('execution_time_ms', 0),
            passed_tests_count=exec_result.get('passed_count', 0),
            total_tests_count=exec_result.get('total_count', 0),
            is_run_only=False,
        )

        progress, created = UserTaskProgress.objects.get_or_create(
            user=user,
            task=task,
            defaults={'attempts_count': 0, 'is_solved': False}
        )
        progress.attempts_count += 1
        progress.last_submission = submission

        if exec_result['is_passed'] and not progress.is_solved:
            progress.is_solved = True
            progress.first_solved_at = timezone.now()
            user.xp += task.xp_reward
            user.save(update_fields=['xp'])

            # Kunlik statistika
            today = timezone.now().date()
            daily, _ = DailyActivity.objects.get_or_create(user=user, date=today)
            daily.problems_solved += 1
            daily.save(update_fields=['problems_solved'])

            # Nishonlarni tekshirish
            solved_total = UserTaskProgress.objects.filter(user=user, is_solved=True).count()
            _check_lab_badge(user, 'first_problem', solved_total, 1)
            _check_lab_badge(user, 'ten_problems', solved_total, 10)
            _check_lab_badge(user, 'fifty_problems', solved_total, 50)

        progress.save()

        if progress.is_solved or progress.attempts_count >= 3:
            sample_solution_unlocked = True
    else:
        # "Yuritish" (Run) bo'lsa, alohida hisoblagich uchun is_run_only=True bilan saqlanadi
        Submission.objects.create(
            user=user,
            task=task,
            code=code,
            status=exec_result['status'],
            is_passed=exec_result['is_passed'],
            compiler_output=exec_result.get('compiler_output', ''),
            stdout=exec_result.get('stdout', ''),
            stderr=exec_result.get('stderr', ''),
            execution_time_ms=exec_result.get('execution_time_ms', 0),
            passed_tests_count=exec_result.get('passed_count', 0),
            total_tests_count=exec_result.get('total_count', 0),
            is_run_only=True,
        )

    return JsonResponse({
        'ok': True,
        'action': action,
        'status': exec_result['status'],
        'is_passed': exec_result['is_passed'],
        'passed_count': exec_result.get('passed_count', 0),
        'total_count': exec_result.get('total_count', 0),
        'execution_time_ms': exec_result.get('execution_time_ms', 0),
        'compiler_output': exec_result.get('compiler_output', ''),
        'stdout': exec_result.get('stdout', ''),
        'stderr': exec_result.get('stderr', ''),
        'error_message': exec_result.get('error_message', ''),
        'table_columns': exec_result.get('table_columns', []),
        'table_rows': exec_result.get('table_rows', []),
        'details': exec_result.get('details', []),
        'sample_solution_unlocked': sample_solution_unlocked,
        'sample_solution': task.sample_solution if sample_solution_unlocked else None,
    })


def _check_lab_badge(user, badge_slug, current_count, target_count):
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
