from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum, Q
from django.utils import timezone
from datetime import timedelta
from .models import Submission, UserTaskProgress, SubmissionStatus
from apps.accounts.models import User
from apps.courses.models import Section, Book
from apps.laboratory.models import LabTask

@login_required
def my_results_view(request):
    """
    Talabaning shaxsiy natijalari va urinishlar tarixi.
    XAVFSIZLIK: Boshqa talabaning natijalariga kirish huquqi server tomonida cheklangan.
    Faqat request.user ning o'z submissions ro'yxati olinadi.
    """
    user = request.user
    submissions = Submission.objects.filter(user=user, is_run_only=False).select_related(
        'task', 'task__language'
    ).order_by('-submitted_at')

    # Status filter
    status_filter = request.GET.get('status')
    if status_filter:
        submissions = submissions.filter(status=status_filter)

    # Aggregates for student
    total_attempts = submissions.count()
    accepted_attempts = submissions.filter(is_passed=True).count()
    solved_problems_count = UserTaskProgress.objects.filter(user=user, is_solved=True).count()

    context = {
        'submissions': submissions[:50],
        'total_attempts': total_attempts,
        'accepted_attempts': accepted_attempts,
        'solved_problems_count': solved_problems_count,
        'status_filter': status_filter,
    }
    return render(request, 'results/my_results.html', context)


@login_required
def leaderboard_view(request):
    """
    Peshqadamlar jadvali (Faollar).
    Davrlar: Haftalik, Oylik, Butun davr.
    Meni ko'rsatma degan talabalar ro'yxatdan yashiriladi.
    """
    period = request.GET.get('davr', 'weekly')
    users_qs = User.objects.filter(is_active=True, hide_from_leaderboard=False).order_by('-xp')

    # Top students
    top_students = users_qs[:30]

    # Current user's rank
    current_user = request.user
    user_rank = None
    if not current_user.hide_from_leaderboard:
        higher_users_count = User.objects.filter(
            is_active=True, hide_from_leaderboard=False, xp__gt=current_user.xp
        ).count()
        user_rank = higher_users_count + 1

    context = {
        'period': period,
        'top_students': top_students,
        'user_rank': user_rank,
        'current_user': current_user,
    }
    return render(request, 'results/leaderboard.html', context)


def is_admin_check(user):
    return user.is_authenticated and (user.is_staff or user.role == 'admin')


@user_passes_test(is_admin_check)
def admin_stats_view(request):
    """
    Admin statistikasi va hisobotlar.
    Talaba, kurs va sana bo'yicha filtrlash.
    Bitta mashqni 3 marta topshirgan talaba uchun:
    3 ta urinish (total_attempts=3) va 1 ta bajarilgan mashq (solved_exercises=1).
    """
    students = User.objects.filter(role='student').order_by('full_name', 'phone')
    sections = Section.objects.all().order_by('name')

    # Query params
    student_id = request.GET.get('talaba', '').strip()
    section_id = request.GET.get('kurs', '').strip()
    date_from = request.GET.get('sana_boshi', '').strip()
    date_to = request.GET.get('sana_oxiri', '').strip()

    # Base submissions queryset
    submissions_qs = Submission.objects.filter(is_run_only=False).select_related(
        'user', 'task', 'task__language', 'task__section'
    )

    # Base progress queryset (UserTaskProgress)
    progress_qs = UserTaskProgress.objects.select_related(
        'user', 'task', 'task__language', 'task__section', 'last_submission'
    )

    if student_id:
        submissions_qs = submissions_qs.filter(user_id=student_id)
        progress_qs = progress_qs.filter(user_id=student_id)

    if section_id:
        submissions_qs = submissions_qs.filter(task__section_id=section_id)
        progress_qs = progress_qs.filter(task__section_id=section_id)

    if date_from:
        submissions_qs = submissions_qs.filter(submitted_at__date__gte=date_from)
        progress_qs = progress_qs.filter(last_attempt_at__date__gte=date_from)

    if date_to:
        submissions_qs = submissions_qs.filter(submitted_at__date__lte=date_to)
        progress_qs = progress_qs.filter(last_attempt_at__date__lte=date_to)

    # 1. Umumiy hisobot ko'rsatkichlari (Submit va Run hisoblagichlari alohida)
    total_submit_attempts_count = submissions_qs.count()
    total_run_attempts_count = Submission.objects.filter(is_run_only=True)
    if student_id:
        total_run_attempts_count = total_run_attempts_count.filter(user_id=student_id)
    if section_id:
        total_run_attempts_count = total_run_attempts_count.filter(task__section_id=section_id)
    if date_from:
        total_run_attempts_count = total_run_attempts_count.filter(submitted_at__date__gte=date_from)
    if date_to:
        total_run_attempts_count = total_run_attempts_count.filter(submitted_at__date__lte=date_to)
    total_run_count = total_run_attempts_count.count()

    total_solved_count = progress_qs.filter(is_solved=True).count()
    active_students_count = submissions_qs.values('user_id').distinct().count()

    # 2. Drill-down ro'yxat: bitta talaba qaysi mashg'ulotni bajargani,
    # necha marta uringani, oxirgi natijasi va qachon ishlagani
    drilldown_list = progress_qs.order_by('-last_attempt_at')[:100]

    context = {
        'students': students,
        'sections': sections,
        'selected_student': student_id,
        'selected_section': section_id,
        'date_from': date_from,
        'date_to': date_to,
        'total_attempts_count': total_submit_attempts_count,
        'total_run_count': total_run_count,
        'total_solved_count': total_solved_count,
        'active_students_count': active_students_count,
        'drilldown_list': drilldown_list,
    }
    return render(request, 'results/admin_stats.html', context)
