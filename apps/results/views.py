from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum, Q, F
from django.utils import timezone
from datetime import timedelta
from .models import Submission, UserTaskProgress, SubmissionStatus
from apps.accounts.models import User
from apps.accounts.decorators import admin_required
from apps.courses.models import Section, Book, LearningPath, ContentStatus, AssignmentSubmission
from apps.courses.services import is_step_completed_by_user
from apps.laboratory.models import LabTask

@login_required
def my_results_view(request):
    """
    Talabaning shaxsiy natijalari va urinishlar tarixi (Laboratoriya + Vazifa/Sinovlar).
    XAVFSIZLIK: Boshqa talabaning natijalariga kirish huquqi server tomonida cheklangan.
    Faqat request.user ning o'z submissions ro'yxati olinadi.
    """
    user = request.user
    submissions = Submission.objects.filter(user=user, is_run_only=False).select_related(
        'task', 'task__language'
    ).order_by('-submitted_at')

    assignment_submissions = AssignmentSubmission.objects.filter(user=user).select_related(
        'assignment', 'assignment__language'
    ).order_by('-submitted_at')

    # Status filter
    status_filter = request.GET.get('status')
    if status_filter:
        submissions = submissions.filter(status=status_filter)

    # Aggregates for student
    total_attempts = submissions.count()
    accepted_attempts = submissions.filter(is_passed=True).count()
    solved_problems_count = UserTaskProgress.objects.filter(user=user, is_solved=True).count()
    passed_assignments_count = assignment_submissions.filter(is_passed=True).values('assignment_id').distinct().count()

    context = {
        'submissions': submissions[:50],
        'assignment_submissions': assignment_submissions[:50],
        'total_attempts': total_attempts,
        'accepted_attempts': accepted_attempts,
        'solved_problems_count': solved_problems_count,
        'passed_assignments_count': passed_assignments_count,
        'status_filter': status_filter,
    }
    return render(request, 'results/my_results.html', context)


@login_required
def leaderboard_view(request):
    """
    Faollar jadvali. "Haftalik" va "Oylik" - aynan shu davrda TO'PLANGAN XP bo'yicha
    (avval umumiy XP bo'yicha saralanardi, shuning uchun haftalik reyting ma'nosiz edi).
    """
    from django.db.models import Value, IntegerField, OuterRef, Subquery
    from django.db.models.functions import Coalesce
    from apps.accounts.models import XPEvent
    from apps.courses.models import UserChapterProgress

    period = request.GET.get('davr', 'weekly')
    if period not in ('weekly', 'monthly', 'all_time'):
        period = 'weekly'
    now = timezone.now()

    students = User.objects.filter(
        is_active=True, hide_from_leaderboard=False, role=User.Role.STUDENT, is_staff=False, is_superuser=False,
    )
    if period == 'all_time':
        ranked = students.annotate(points=F('xp'))
    else:
        cutoff = now - timedelta(days=7 if period == 'weekly' else 30)
        period_xp = XPEvent.objects.filter(user=OuterRef('pk'), created_at__gte=cutoff).values('user')             .annotate(total=Sum('amount')).values('total')
        ranked = students.annotate(points=Coalesce(Subquery(period_xp, output_field=IntegerField()), Value(0)))
    ranked = ranked.filter(points__gt=0).order_by('-points', 'date_joined')

    top_students = list(ranked[:50])
    ids = [u.id for u in top_students]
    chapters = dict(UserChapterProgress.objects.filter(user_id__in=ids, is_completed=True)
                    .values('user_id').annotate(c=Count('id')).values_list('user_id', 'c'))
    labs = dict(UserTaskProgress.objects.filter(user_id__in=ids, is_solved=True)
                .values('user_id').annotate(c=Count('id')).values_list('user_id', 'c'))
    for u in top_students:
        u.chapters_done = chapters.get(u.id, 0)
        u.labs_solved = labs.get(u.id, 0)

    current_user = request.user
    user_rank = None
    user_points = 0
    points_to_next = None
    if not current_user.hide_from_leaderboard and not getattr(current_user, 'is_admin_user', False):
        me = ranked.filter(pk=current_user.pk).first()
        if me is not None:
            user_points = me.points
            user_rank = ranked.filter(points__gt=me.points).count() + 1
            above = ranked.filter(points__gt=me.points).order_by('points').first()
            if above is not None:
                points_to_next = above.points - me.points + 1

    context = {
        'period': period,
        'top_students': top_students,
        'user_rank': user_rank,
        'user_points': user_points,
        'points_to_next': points_to_next,
        'current_user': current_user,
        'updated_at': now,
    }
    return render(request, 'results/leaderboard.html', context)


@admin_required
def admin_stats_view(request):
    """
    Admin statistikasi va hisobotlar.
    Talaba, kurs va sana bo'yicha filtrlash.
    Bitta mashqni 3 marta topshirgan talaba uchun:
    3 ta urinish (total_attempts=3) va 1 ta bajarilgan mashq (solved_exercises=1).
    """
    from datetime import datetime
    students = User.objects.filter(role='student').order_by('full_name', 'phone')
    sections = Section.objects.all().order_by('name')

    # Query params bilan xavfsiz ishlash (noto'g'ri qiymatlarda 500 bermaydi)
    student_id_raw = request.GET.get('talaba', '').strip()
    student_id = int(student_id_raw) if student_id_raw.isdigit() else None

    section_id_raw = request.GET.get('kurs', '').strip()
    section_id = int(section_id_raw) if section_id_raw.isdigit() else None

    date_from_raw = request.GET.get('sana_boshi', '').strip()
    date_to_raw = request.GET.get('sana_oxiri', '').strip()

    date_from = None
    if date_from_raw:
        try:
            date_from = datetime.strptime(date_from_raw, '%Y-%m-%d').date()
        except ValueError:
            date_from = None

    date_to = None
    if date_to_raw:
        try:
            date_to = datetime.strptime(date_to_raw, '%Y-%m-%d').date()
        except ValueError:
            date_to = None

    # Base submissions queryset
    submissions_qs = Submission.objects.filter(is_run_only=False).select_related(
        'user', 'task', 'task__language', 'task__section'
    )

    # Base progress queryset (UserTaskProgress)
    progress_qs = UserTaskProgress.objects.select_related(
        'user', 'task', 'task__language', 'task__section', 'last_submission'
    )

    if student_id is not None:
        submissions_qs = submissions_qs.filter(user_id=student_id)
        progress_qs = progress_qs.filter(user_id=student_id)

    if section_id is not None:
        submissions_qs = submissions_qs.filter(task__section_id=section_id)
        progress_qs = progress_qs.filter(task__section_id=section_id)

    if date_from is not None:
        submissions_qs = submissions_qs.filter(submitted_at__date__gte=date_from)
        progress_qs = progress_qs.filter(last_attempt_at__date__gte=date_from)

    if date_to is not None:
        submissions_qs = submissions_qs.filter(submitted_at__date__lte=date_to)
        progress_qs = progress_qs.filter(last_attempt_at__date__lte=date_to)

    # 1. Umumiy hisobot ko'rsatkichlari (Submit va Run hisoblagichlari alohida)
    total_submit_attempts_count = submissions_qs.count()
    total_run_attempts_count = Submission.objects.filter(is_run_only=True)
    if student_id is not None:
        total_run_attempts_count = total_run_attempts_count.filter(user_id=student_id)
    if section_id is not None:
        total_run_attempts_count = total_run_attempts_count.filter(task__section_id=section_id)
    if date_from is not None:
        total_run_attempts_count = total_run_attempts_count.filter(submitted_at__date__gte=date_from)
    if date_to is not None:
        total_run_attempts_count = total_run_attempts_count.filter(submitted_at__date__lte=date_to)
    total_run_count = total_run_attempts_count.count()

    total_solved_count = progress_qs.filter(is_solved=True).count()
    active_students_count = submissions_qs.values('user_id').distinct().count()

    # 2. Drill-down ro'yxat: bitta talaba qaysi mashg'ulotni bajargani,
    # necha marta uringani, oxirgi natijasi va qachon ishlagani
    drilldown_list = progress_qs.order_by('-last_attempt_at')[:100]

    # 3. O'quv yo'llari bo'yicha talabalar progressi (5-ISH)
    published_paths = list(
        LearningPath.objects.filter(status=ContentStatus.PUBLISHED)
        .select_related('language', 'section')
        .prefetch_related('steps__book', 'steps__material', 'steps__lab_task', 'steps__assignment')
        .order_by('order', 'id')
    )
    filtered_students = students.filter(id=student_id) if student_id else students[:30]
    student_paths_progress = []
    for stu in filtered_students:
        for lp in published_paths:
            if section_id and lp.section_id and lp.section_id != section_id:
                continue
            steps = list(lp.steps.all())
            total_s = len(steps)
            done_s = sum(1 for st in steps if is_step_completed_by_user(stu, st))
            pct = int((done_s / total_s) * 100) if total_s > 0 else 0
            student_paths_progress.append({
                'student': stu,
                'path': lp,
                'completed_steps': done_s,
                'total_steps': total_s,
                'percent': pct,
            })

    context = {
        'students': students,
        'sections': sections,
        'selected_student': str(student_id) if student_id else '',
        'selected_section': str(section_id) if section_id else '',
        'date_from': date_from_raw if date_from else '',
        'date_to': date_to_raw if date_to else '',
        'total_attempts_count': total_submit_attempts_count,
        'total_run_count': total_run_count,
        'total_solved_count': total_solved_count,
        'active_students_count': active_students_count,
        'drilldown_list': drilldown_list,
        'student_paths_progress': student_paths_progress,
    }
    return render(request, 'results/admin_stats.html', context)
