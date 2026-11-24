from django.utils import timezone
from datetime import timedelta

def user_learning_context(request):
    context = {
        'current_year': timezone.now().year,
        'last_reading_progress': None,
        'active_students_count': 0,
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
