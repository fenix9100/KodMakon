from django.utils import timezone


class DailyActivityMiddleware:
    """
    Talaba bugun birinchi marta saytga kirganda (login qilmasdan, mavjud sessiya bilan ham)
    ketma-ket kunlar sonini yangilaydi. Kuniga bir martagina bazaga yozadi.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and user.last_activity_date != timezone.localdate():
            try:
                from .gamification import touch_daily_activity
                touch_daily_activity(user)
            except Exception:
                pass
        return self.get_response(request)
