from django.conf import settings
from django.utils import timezone
from datetime import timedelta

def user_learning_context(request):
    is_admin = False
    is_preview = False
    if request.user.is_authenticated:
        is_admin = getattr(request.user, 'is_admin_user', False)
        is_preview = is_admin and bool(request.session.get('teacher_preview_mode', False))

    context = {
        'current_year': timezone.now().year,
        'site_name': getattr(settings, 'SITE_NAME', 'KodMakon'),
        'site_tagline': getattr(settings, 'SITE_TAGLINE', ''),
        'asset_version': getattr(settings, 'ASSET_VERSION', '1'),
        # Demo parollar faqat lokal ishlab chiqishda ko'rsatiladi (production'da hech qachon)
        'show_demo_accounts': bool(getattr(settings, 'DEBUG', False)),
        'last_reading_progress': None,
        'active_students_count': 0,
        'is_teacher_preview': is_preview,
    }
    if request.user.is_authenticated:
        # Get last accessed chapter progress
        try:
            from apps.courses.models import UserChapterProgress
            last_progress = UserChapterProgress.objects.filter(
                user=request.user
            ).select_related('chapter', 'chapter__book').order_by('-last_read_at').first()
            context['last_reading_progress'] = last_progress
        except Exception:
            pass

    # Count recently active users
    try:
        from apps.accounts.models import User
        fifteen_mins_ago = timezone.now() - timedelta(minutes=15)
        context['active_students_count'] = User.objects.filter(
            last_activity_date=timezone.now().date()
        ).count()
    except Exception:
        pass

    return context
