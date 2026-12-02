"""
Gamifikatsiya: XP, ketma-ket kunlar (streak) va nishonlar.

Barcha XP berish shu yerdagi `award_xp` orqali o'tadi:
- atomar (F() ifodasi) - parallel so'rovlarda XP yo'qolmaydi yoki ikki marta qo'shilmaydi;
- har bir berilish XPEvent jadvaliga yoziladi (haftalik/oylik reyting uchun).
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from .models import User, Badge, UserBadge, DailyActivity, XPEvent

DEFAULT_BADGES = [
    {"slug": "first_step", "name": "Birinchi qadam", "description": "Birinchi bobni oching", "target_count": 1, "icon": "bi-flag"},
    {"slug": "ten_chapters", "name": "10 bob", "description": "10 ta bobni oxirigacha o'qing", "target_count": 10, "icon": "bi-book"},
    {"slug": "whole_book", "name": "Butun kitob", "description": "Bitta kitobning hamma boblarini o'qing (%)", "target_count": 100, "icon": "bi-journal-check"},
    {"slug": "streak_3", "name": "3 kun ketma-ket", "description": "3 kun to'xtamay o'qing", "target_count": 3, "icon": "bi-fire"},
    {"slug": "streak_7", "name": "Bir hafta to'xtamay", "description": "7 kun ketma-ket o'qing", "target_count": 7, "icon": "bi-lightning-charge"},
    {"slug": "streak_30", "name": "Bir oy to'xtamay", "description": "30 kun ketma-ket o'qing", "target_count": 30, "icon": "bi-trophy"},
    {"slug": "first_problem", "name": "Birinchi masala", "description": "Laboratoriyada 1 masala yeching", "target_count": 1, "icon": "bi-code-slash"},
    {"slug": "ten_problems", "name": "10 masala", "description": "10 ta lab masala yeching", "target_count": 10, "icon": "bi-check2-circle"},
    {"slug": "fifty_problems", "name": "50 masala", "description": "50 ta lab masala yeching", "target_count": 50, "icon": "bi-stars"},
    {"slug": "homework_1", "name": "Uy vazifasi", "description": "Birinchi uy vazifasini topshiring", "target_count": 1, "icon": "bi-pencil-square"},
    {"slug": "top_student", "name": "A'lochi", "description": "Kamida 3 ta vazifada 90% va undan yuqori ball oling", "target_count": 3, "icon": "bi-mortarboard"},
    {"slug": "ten_exercises", "name": "10 mashq", "description": "10 ta mashqqa javob yozing", "target_count": 10, "icon": "bi-file-text"},
    {"slug": "ten_hours", "name": "10 soat", "description": "Jami 10 soat o'qing", "target_count": 10, "icon": "bi-clock-history"},
]


def ensure_default_badges(update_existing: bool = False) -> int:
    created = 0
    for b in DEFAULT_BADGES:
        defaults = {k: b[k] for k in ("name", "description", "target_count", "icon")}
        if update_existing:
            _, was_created = Badge.objects.update_or_create(slug=b["slug"], defaults=defaults)
        else:
            _, was_created = Badge.objects.get_or_create(slug=b["slug"], defaults=defaults)
        created += int(was_created)
    return created


def _counts_xp(user) -> bool:
    """Admin/o'qituvchi reytingga kirmaydi va XP olmaydi."""
    return bool(user and user.is_authenticated and not getattr(user, 'is_admin_user', False))


def award_xp(user, amount: int, reason: str, object_id=None) -> bool:
    """XP ni atomar qo'shadi va tarixga yozadi."""
    if not _counts_xp(user) or not amount or amount <= 0:
        return False
    with transaction.atomic():
        User.objects.filter(pk=user.pk).update(xp=F('xp') + amount)
        XPEvent.objects.create(user=user, amount=amount, reason=reason, object_id=object_id)
    user.refresh_from_db(fields=['xp'])
    return True


def touch_daily_activity(user) -> None:
    """
    Talaba bugun birinchi marta faol bo'lganda ketma-ket kunlar sonini yangilaydi.
    (Avval faqat login paytida yangilanardi - uzoq sessiyada streak "uzilib" qolardi.)
    """
    if not user or not user.is_authenticated:
        return
    today = timezone.localdate()
    if user.last_activity_date == today:
        return
    if user.last_activity_date == today - timedelta(days=1):
        new_streak = (user.streak_days or 0) + 1
    else:
        new_streak = 1
    User.objects.filter(pk=user.pk).update(streak_days=new_streak, last_activity_date=today)
    user.streak_days = new_streak
    user.last_activity_date = today
    DailyActivity.objects.get_or_create(user=user, date=today)
    refresh_badges(user, only={'streak_3', 'streak_7', 'streak_30'})


def _badge_progress(user) -> dict:
    from apps.courses.models import (
        Book, Chapter, ContentStatus, UserChapterProgress, AssignmentSubmission, ChapterExerciseAnswer,
    )
    from apps.results.models import UserTaskProgress

    chapters_done = UserChapterProgress.objects.filter(user=user, is_completed=True).count()
    chapters_opened = UserChapterProgress.objects.filter(user=user).count()
    solved = UserTaskProgress.objects.filter(user=user, is_solved=True).count()
    submitted_asg = AssignmentSubmission.objects.filter(user=user).values('assignment_id').distinct().count()
    best_scores = AssignmentSubmission.objects.filter(user=user).values('assignment_id').annotate(best=Max('score'))
    top_count = sum(1 for row in best_scores if (row['best'] or 0) >= 90)
    exercises = ChapterExerciseAnswer.objects.filter(user=user).count()
    hours = (user.total_study_minutes or 0) // 60

    best_book_pct = 0
    done_ids = set(UserChapterProgress.objects.filter(user=user, is_completed=True).values_list('chapter_id', flat=True))
    if done_ids:
        book_ids = Chapter.objects.filter(id__in=done_ids).values_list('book_id', flat=True).distinct()
        for book in Book.objects.filter(id__in=book_ids, status=ContentStatus.PUBLISHED):
            ch_ids = list(book.chapters.filter(status=ContentStatus.PUBLISHED).values_list('id', flat=True))
            if ch_ids:
                pct = int(len(done_ids.intersection(ch_ids)) * 100 / len(ch_ids))
                best_book_pct = max(best_book_pct, pct)

    streak = user.streak_days or 0
    return {
        'first_step': chapters_opened,
        'ten_chapters': chapters_done,
        'whole_book': best_book_pct,
        'streak_3': streak, 'streak_7': streak, 'streak_30': streak,
        'first_problem': solved, 'ten_problems': solved, 'fifty_problems': solved,
        'homework_1': submitted_asg,
        'top_student': top_count,
        'ten_exercises': exercises,
        'ten_hours': hours,
    }


def refresh_badges(user, only=None) -> list:
    """Barcha nishonlar progressini bazadagi haqiqiy ma'lumotdan qayta hisoblaydi. Yangi ochilganlarni qaytaradi."""
    if not _counts_xp(user):
        return []
    progress = _badge_progress(user)
    newly = []
    badges = Badge.objects.filter(slug__in=list(progress.keys()))
    if only:
        badges = badges.filter(slug__in=list(only))
    existing = {ub.badge_id: ub for ub in UserBadge.objects.filter(user=user, badge__in=badges)}
    now = timezone.now()
    for badge in badges:
        value = int(progress.get(badge.slug, 0))
        ub = existing.get(badge.id)
        if ub is None:
            ub = UserBadge(user=user, badge=badge, current_progress=0)
        # Streak kabi kamayishi mumkin bo'lgan ko'rsatkichlarda eng yaxshi natija saqlanadi
        ub.current_progress = max(ub.current_progress or 0, value) if ub.is_unlocked else value
        if not ub.is_unlocked and value >= (badge.target_count or 1):
            ub.is_unlocked = True
            ub.unlocked_at = now
            newly.append(badge)
        ub.save()
    return newly
