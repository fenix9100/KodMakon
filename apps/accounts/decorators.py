from functools import wraps
from urllib.parse import quote
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from .models import User


def admin_required(view_func):
    """
    Faqat administrator va xodimlar uchun kirish nazoratchisi.
    Mehmon bo'lsa /kirish/?next=<path> ga yo'naltiradi.
    Oddiy talaba kirmoqchi bo'lsa server PermissionDenied (HTTP 403 Forbidden) chiqaradi.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            next_path = quote(request.get_full_path())
            return redirect(f"/kirish/?next={next_path}")
        if request.user.role != User.Role.ADMIN and not request.user.is_staff and not request.user.is_superuser:
            raise PermissionDenied("Sizda boshqaruv paneliga kirish huquqi yo'q. Ushbu sahifa faqat platforma ma'murlari uchun mo'ljallangan.")
        return view_func(request, *args, **kwargs)
    return _wrapped_view
