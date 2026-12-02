import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count, F
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .models import LabLanguage, LabTask
from apps.courses.models import ContentStatus
from apps.courses.services import check_lab_or_assignment_lock
from apps.results.models import Submission, UserTaskProgress
from apps.accounts.models import DailyActivity
from apps.accounts.gamification import award_xp, refresh_badges
from apps.accounts import throttle
from apps.sandbox.grading import (
    execute_task_code, grade_answer_task, parse_choice_options, shuffled_reorder_lines, ANSWER_FORMATS,
    runtime_available,
)

SOLUTION_UNLOCK_ATTEMPTS = 3


def _is_preview(request) -> bool:
    user = request.user
    return getattr(user, 'is_admin_user', False) or bool(request.session.get('teacher_preview_mode', False))


def _get_task_for_user(user, slug):
    if getattr(user, 'is_admin_user', False):
        return get_object_or_404(LabTask.objects.select_related('language', 'chapter__book', 'book'), slug=slug)
    return get_object_or_404(LabTask.objects.select_related('language', 'chapter__book', 'book'),
                             slug=slug, status=ContentStatus.PUBLISHED)


@login_required
def lab_list_view(request):
    """
    Laboratoriya masalalari katalogi.
    Filtrlar: Til, Mavzu, Qiyinlik, Format, Holat, Qidiruv.
    """
    user = request.user
    base_qs = LabTask.objects.filter(status=ContentStatus.PUBLISHED)
    tasks = base_qs.select_related('language', 'section', 'chapter__book', 'book')
    languages = list(LabLanguage.objects.all().order_by('order', 'name'))
    for lang in languages:
        lang.runtime_ok = runtime_available(lang.code)

    solved_task_ids = set(
        UserTaskProgress.objects.filter(user=user, is_solved=True).values_list('task_id', flat=True)
    )

    lang_code = request.GET.get('til', '').strip()
    difficulty = request.GET.get('qiyinlik', '').strip()
    task_format = request.GET.get('format', '').strip()
    status_filter = request.GET.get('holat', '').strip()
    topic = request.GET.get('mavzu', '').strip()
    q = request.GET.get('q', '').strip()

    if lang_code:
        tasks = tasks.filter(language__code=lang_code)
    if difficulty in LabTask.Difficulty.values:
        tasks = tasks.filter(difficulty=difficulty)
    if task_format in LabTask.Format.values:
        tasks = tasks.filter(task_format=task_format)
    if topic:
        tasks = tasks.filter(topic=topic)
    if q:
        tasks = tasks.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(topic__icontains=q))
    if status_filter == 'yechilgan':
        tasks = tasks.filter(id__in=solved_task_ids)
    elif status_filter == 'yechilmagan':
        tasks = tasks.exclude(id__in=solved_task_ids)

    topic_qs = base_qs.exclude(topic='')
    if lang_code:
        topic_qs = topic_qs.filter(language__code=lang_code)
    topics = topic_qs.values('topic').annotate(cnt=Count('id')).order_by('topic')

    tasks = tasks.order_by('order', 'id')
    page_obj = Paginator(tasks, 40).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    locked_task_reasons = {}
    for t in page_obj.object_list:
        if t.book_id or t.learning_path_steps.exists():
            is_lck, lck_reason, _ = check_lab_or_assignment_lock(user, lab_task=t)
            if is_lck:
                locked_task_reasons[t.id] = lck_reason

    context = {
        'tasks': page_obj.object_list,
        'page_obj': page_obj,
        'query_string': params.urlencode(),
        'tasks_count': page_obj.paginator.count,
        'languages': languages,
        'topics': topics,
        'solved_count': len(solved_task_ids),
        'total_all_tasks': base_qs.count(),
        'current_lang': lang_code,
        'current_difficulty': difficulty,
        'current_format': task_format,
        'current_status': status_filter,
        'current_topic': topic,
        'q': q,
        'solved_task_ids': solved_task_ids,
        'locked_task_reasons': locked_task_reasons,
        'locked_task_ids': set(locked_task_reasons.keys()),
        'formats': LabTask.Format.choices,
        'difficulties': LabTask.Difficulty.choices,
    }
    return render(request, 'laboratory/lab_list.html', context)


@login_required
@ensure_csrf_cookie
def lab_detail_view(request, slug):
    """
    Laboratoriya masalasining interaktiv muhiti.
    Talaba avval kod yozgan bo'lsa, o'zining oxirgi kodi tiklanadi; aks holda boshlang'ich shablon.
    """
    user = request.user
    task = _get_task_for_user(user, slug)

    is_locked, lock_reason, blocking_book = check_lab_or_assignment_lock(user, lab_task=task)
    if is_locked:
        return render(request, 'laboratory/lab_locked.html', {
            'task': task, 'lock_reason': lock_reason, 'blocking_book': blocking_book,
        }, status=403)

    test_cases = list(task.test_cases.all().order_by('order', 'id'))
    visible_tests = [tc for tc in test_cases if not tc.is_hidden]

    progress = UserTaskProgress.objects.filter(user=user, task=task).first()
    attempts_count = progress.attempts_count if progress else 0
    is_solved = bool(progress and progress.is_solved)
    is_admin = getattr(user, 'is_admin_user', False)
    can_reveal_solution = is_admin or is_solved or attempts_count >= SOLUTION_UNLOCK_ATTEMPTS
    solution_visible = is_admin or is_solved or bool(progress and progress.solution_viewed)

    last_submission = Submission.objects.filter(user=user, task=task).order_by('-submitted_at').first()
    if task.task_format in ANSWER_FORMATS:
        current_code = ''
    else:
        current_code = last_submission.code if last_submission else (task.starter_code or '')

    next_task = LabTask.objects.filter(status=ContentStatus.PUBLISHED, language=task.language).filter(
        Q(order__gt=task.order) | Q(order=task.order, id__gt=task.id)
    ).order_by('order', 'id').first()

    context = {
        'task': task,
        'visible_tests': visible_tests if task.task_format not in ANSWER_FORMATS else [],
        'all_tests_count': len(test_cases),
        'hidden_tests_count': len(test_cases) - len(visible_tests),
        'current_code': current_code,
        'attempts_count': attempts_count,
        'is_solved': is_solved,
        'can_reveal_solution': can_reveal_solution,
        'solution_visible': solution_visible,
        'unlock_attempts': SOLUTION_UNLOCK_ATTEMPTS,
        'next_task': next_task,
        'is_sql': task.language.code == 'sql',
        'is_answer_format': task.task_format in ANSWER_FORMATS,
        'choice_options': list(enumerate(parse_choice_options(task.choice_options), start=1)),
        'multi_answer': len([c for c in (task.correct_choices or '').replace(';', ',').split(',') if c.strip()]) > 1,
        'reorder_lines': shuffled_reorder_lines(task, user.pk) if task.task_format == 'reorder' else [],
        'editor_mode': (task.language.editor_mode or task.language.code or 'python'),
        'is_preview': _is_preview(request),
        'runtime_ok': task.task_format in ('predict_output', 'multiple_choice') or runtime_available(task.language.code),
    }
    return render(request, 'laboratory/lab_detail.html', context)


def _parse_body(request):
    if request.content_type == 'application/json':
        try:
            body = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):
            return None
        return body if isinstance(body, dict) else None
    return request.POST


def _record_submission(user, task, code, result, *, is_run_only):
    return Submission.objects.create(
        user=user, task=task, code=code[:60000],
        status=result['status'], is_passed=bool(result['is_passed']) and not is_run_only,
        compiler_output=(result.get('compiler_output') or '')[:20000],
        stdout=(result.get('stdout') or '')[:20000],
        stderr=(result.get('stderr') or '')[:20000],
        execution_time_ms=int(result.get('execution_time_ms') or 0),
        passed_tests_count=int(result.get('passed_count') or 0),
        total_tests_count=int(result.get('total_count') or 0),
        is_run_only=is_run_only,
    )


@login_required
@require_POST
def lab_execute_api(request, slug):
    """
    Kod ijrosi API (Yuritish / Yuborish).
    POST /lab/<slug>/execute/  JSON: {action: run|submit, code, custom_stdin, answer}
    """
    user = request.user
    task = _get_task_for_user(user, slug)

    is_locked, lock_reason, _ = check_lab_or_assignment_lock(user, lab_task=task)
    if is_locked:
        return JsonResponse({'ok': False, 'error': lock_reason}, status=403)

    limit = getattr(settings, 'CODE_RUN_RATE_LIMIT', 20)
    if not throttle.hit('lab-exec', str(user.pk), limit, 60):
        wait = throttle.retry_after('lab-exec', str(user.pk), 60)
        return JsonResponse({'ok': False, 'error': f"Juda ko'p so'rov yuborildi. {wait} soniyadan keyin qayta urinib ko'ring."}, status=429)

    body = _parse_body(request)
    if body is None:
        return JsonResponse({'ok': False, 'error': "So'rov formati noto'g'ri (JSON kutilgan)."}, status=400)

    action = str(body.get('action', 'run'))
    is_submit = action == 'submit'
    is_answer_format = task.task_format in ANSWER_FORMATS

    if is_answer_format:
        answer = body.get('answer')
        if not is_submit:
            return JsonResponse({'ok': False, 'error': "Bu masala turida faqat «Tekshirish» mavjud."}, status=400)
        result = grade_answer_task(task, answer)
        if isinstance(answer, (list, tuple)):
            stored_code = result.get('submitted_code') or json.dumps(answer, ensure_ascii=False)
        else:
            stored_code = str(answer or '')
    else:
        code = body.get('code', '')
        custom_stdin = body.get('custom_stdin', '')
        if not isinstance(code, str) or not isinstance(custom_stdin, str):
            return JsonResponse({'ok': False, 'error': "Kod matn ko'rinishida yuborilishi kerak."}, status=400)
        if not code.strip():
            return JsonResponse({'ok': False, 'error': "Kod bo'sh bo'lishi mumkin emas."}, status=400)
        result = execute_task_code(task=task, code=code, is_submit=is_submit, custom_stdin=custom_stdin)
        stored_code = code

    response = {
        'ok': True,
        'action': action,
        'is_teacher_preview': _is_preview(request),
        'xp_awarded': 0,
        'attempts_count': None,
        'solution_can_reveal': False,
        'notice': '',
    }

    # Ijro muhiti yo'q yoki testlar kiritilmagan: urinish hisoblanmaydi
    if result['status'] in ('runtime_unavailable', 'no_tests'):
        response.update(result)
        response['notice'] = "Bu urinish hisobga olinmadi."
        return JsonResponse(response)

    if _is_preview(request):
        response.update(result)
        response['solution_can_reveal'] = True
        return JsonResponse(response)

    if not is_submit:
        _record_submission(user, task, stored_code, result, is_run_only=True)
        response.update(result)
        return JsonResponse(response)

    with transaction.atomic():
        submission = _record_submission(user, task, stored_code, result, is_run_only=False)
        progress, _ = UserTaskProgress.objects.select_for_update().get_or_create(
            user=user, task=task, defaults={'attempts_count': 0, 'is_solved': False}
        )
        progress.attempts_count += 1
        progress.last_submission = submission
        just_solved = bool(result['is_passed']) and not progress.is_solved
        if just_solved:
            progress.is_solved = True
            progress.first_solved_at = timezone.now()
        progress.save()

    if just_solved:
        if progress.solution_viewed:
            response['notice'] = "Masala yechildi. Namuna yechim avval ko'rilgani uchun XP berilmadi."
        elif award_xp(user, task.xp_reward, 'lab', object_id=task.id):
            response['xp_awarded'] = task.xp_reward
        daily, _ = DailyActivity.objects.get_or_create(user=user, date=timezone.localdate())
        DailyActivity.objects.filter(pk=daily.pk).update(problems_solved=F('problems_solved') + 1)
        refresh_badges(user, only={'first_problem', 'ten_problems', 'fifty_problems'})

    response.update(result)
    response['attempts_count'] = progress.attempts_count
    response['solution_can_reveal'] = progress.is_solved or progress.attempts_count >= SOLUTION_UNLOCK_ATTEMPTS
    return JsonResponse(response)


@login_required
@require_POST
def lab_reveal_solution_api(request, slug):
    """
    Namuna yechimni ochish. Faqat masala yechilgan yoki kamida 3 marta yuborilgan bo'lsa.
    Yechilmagan masalada yechim ko'rilsa, keyin yechilganda XP berilmaydi.
    """
    user = request.user
    task = _get_task_for_user(user, slug)
    if _is_preview(request):
        return JsonResponse({'ok': True, 'solution': task.sample_solution or "(Namuna yechim kiritilmagan)"})
    progress = UserTaskProgress.objects.filter(user=user, task=task).first()
    attempts = progress.attempts_count if progress else 0
    solved = bool(progress and progress.is_solved)
    if not solved and attempts < SOLUTION_UNLOCK_ATTEMPTS:
        return JsonResponse({'ok': False, 'error': f"Namuna yechim {SOLUTION_UNLOCK_ATTEMPTS} marta yuborganingizdan keyin ochiladi "
                                                   f"(hozir: {attempts})."}, status=403)
    if progress and not progress.solution_viewed:
        progress.solution_viewed = True
        progress.solution_viewed_at = timezone.now()
        progress.save(update_fields=['solution_viewed', 'solution_viewed_at'])
    return JsonResponse({'ok': True, 'solution': task.sample_solution or "(Namuna yechim kiritilmagan)",
                         'xp_forfeited': not solved})
