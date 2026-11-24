import os
from pathlib import Path
from datetime import timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from .models import User, UserDevice, Badge, UserBadge, DailyActivity
from apps.courses.models import Book, Chapter, UserChapterProgress
from apps.results.models import UserTaskProgress, Submission

ALLOWED_AVATAR_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_AVATAR_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB

def sanitize_redirect_url(url: str, request) -> str:
    if not url:
        return 'accounts:cabinet'
    # Check if relative or host matches request
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return url
    return 'accounts:cabinet'

def normalize_phone(phone_raw: str) -> str:
    cleaned = phone_raw.strip().replace(" ", "").replace("-", "")
    if cleaned.startswith("998") and not cleaned.startswith("+998"):
        cleaned = "+" + cleaned
    elif not cleaned.startswith("+") and len(cleaned) == 9:
        cleaned = "+998" + cleaned
    return cleaned


def login_view(request):
    if request.user.is_authenticated:
        raw_next = request.GET.get('keyin') or request.GET.get('next') or ''
        return redirect(sanitize_redirect_url(raw_next, request))

    if request.method == 'POST':
        phone_raw = request.POST.get('phone', '')
        password = request.POST.get('password', '')
        raw_next = request.POST.get('next') or request.GET.get('keyin') or request.GET.get('next') or ''
        next_url = sanitize_redirect_url(raw_next, request)

        phone = normalize_phone(phone_raw)
        user = authenticate(request, username=phone, password=password)

        if user is not None:
            if not user.is_active:
                messages.error(request, "Hisobingiz faol emas. Administratorga murojaat qiling.")
                return render(request, 'accounts/login.html', {'phone': phone_raw, 'next': next_url})

            login(request, user)

            # Device management (Multi-device session tracking)
            user_agent = request.META.get('HTTP_USER_AGENT', 'Noma\'lum brauzer')
            ip = request.META.get('REMOTE_ADDR')
            session_key = request.session.session_key
            
            # Simple device identifier
            device_name = "Desktop / Brauzer"
            if 'Mobile' in user_agent:
                device_name = "Mobil qurilma"
            elif 'Chrome' in user_agent:
                device_name = "Chrome (Windows/Mac)"
            elif 'Firefox' in user_agent:
                device_name = "Firefox"

            if session_key:
                UserDevice.objects.update_or_create(
                    session_key=session_key,
                    defaults={
                        'user': user,
                        'device_name': device_name,
                        'ip_address': ip,
                        'user_agent': user_agent[:250],
                    }
                )

            # Check devices count (PySphere limits to 2 concurrent devices)
            active_devices_count = UserDevice.objects.filter(user=user).count()
            if active_devices_count > 2:
                messages.warning(request, "Diqqat: Sizda 2 tadan ortiq faol qurilma aniqlandi. Profilingizdan ortiqchalarini chiqarishingiz mumkin.")

            # Update streak and activity
            today = timezone.now().date()
            if user.last_activity_date != today:
                if user.last_activity_date == today - timedelta(days=1):
                    user.streak_days += 1
                else:
                    user.streak_days = 1
                user.last_activity_date = today
                user.save(update_fields=['streak_days', 'last_activity_date'])

            return redirect(next_url)
        else:
            messages.error(request, "Telefon raqami yoki parol noto'g'ri kiritildi.")
            return render(request, 'accounts/login.html', {'phone': phone_raw, 'next': next_url})

    next_url = request.GET.get('keyin') or request.GET.get('next') or ''
    return render(request, 'accounts/login.html', {'next': next_url})


def logout_view(request):
    if request.user.is_authenticated and request.session.session_key:
        UserDevice.objects.filter(session_key=request.session.session_key).delete()
    logout(request)
    messages.info(request, "Tizimdan muvaffaqiyatli chiqdingiz.")
    return redirect('courses:catalog')


@login_required
def cabinet_view(request):
    user = request.user
    
    # 1. Last reading chapter progress ("Davom ettirish" kartasi)
    last_progress = UserChapterProgress.objects.filter(
        user=user
    ).select_related('chapter', 'chapter__book', 'chapter__book__section').order_by('-last_read_at').first()

    # 2. Books progress
    books = Book.objects.filter(status='published').prefetch_related('chapters')
    books_data = []
    for b in books:
        total_ch = b.chapters.count()
        read_ch = UserChapterProgress.objects.filter(user=user, chapter__book=b, is_completed=True).count()
        percent = int((read_ch / total_ch * 100)) if total_ch > 0 else 0
        books_data.append({
            'book': b,
            'total_chapters': total_ch,
            'read_chapters': read_ch,
            'percent': percent,
        })

    # 3. Badges
    all_badges = Badge.objects.all().order_by('id')
    user_badges_dict = {ub.badge_id: ub for ub in UserBadge.objects.filter(user=user)}
    badges_list = []
    for bg in all_badges:
        ub = user_badges_dict.get(bg.id)
        badges_list.append({
            'badge': bg,
            'is_unlocked': ub.is_unlocked if ub else False,
            'progress': ub.current_progress if ub else 0,
            'target': bg.target_count,
        })
    unlocked_badges_count = sum(1 for b in badges_list if b['is_unlocked'])

    # 4. Solved labs and attempts
    solved_labs_count = UserTaskProgress.objects.filter(user=user, is_solved=True).count()
    total_attempts_count = Submission.objects.filter(user=user, is_run_only=False).count()

    # 5. Activity Heatmap (Last 12 weeks / 84 days)
    today = timezone.now().date()
    start_date = today - timedelta(days=83)
    activities = DailyActivity.objects.filter(user=user, date__gte=start_date)
    activity_map = {a.date: a for a in activities}

    heatmap_days = []
    curr = start_date
    while curr <= today:
        act = activity_map.get(curr)
        mins = act.minutes_spent if act else 0
        level = 0
        if mins > 45:
            level = 4
        elif mins > 25:
            level = 3
        elif mins > 10:
            level = 2
        elif mins > 0:
            level = 1

        heatmap_days.append({
            'date': curr,
            'minutes': mins,
            'level': level,
            'is_today': (curr == today),
        })
        curr += timedelta(days=1)

    # 6. Recent activity timeline
    recent_readings = UserChapterProgress.objects.filter(user=user).select_related('chapter', 'chapter__book').order_by('-last_read_at')[:5]

    context = {
        'user': user,
        'last_progress': last_progress,
        'books_data': books_data,
        'badges_list': badges_list,
        'unlocked_badges_count': unlocked_badges_count,
        'total_badges_count': len(all_badges),
        'solved_labs_count': solved_labs_count,
        'total_attempts_count': total_attempts_count,
        'heatmap_days': heatmap_days,
        'recent_readings': recent_readings,
    }
    return render(request, 'accounts/cabinet.html', context)


@login_required
def profile_view(request):
    user = request.user
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_info':
            user.full_name = request.POST.get('full_name', user.full_name).strip()[:150]
            user.telegram = request.POST.get('telegram', user.telegram).strip()[:100]
            if 'avatar' in request.FILES:
                avatar_file = request.FILES['avatar']
                ext = Path(avatar_file.name).suffix.lower()
                if ext not in ALLOWED_AVATAR_EXTENSIONS:
                    messages.error(request, "Faqat ruxsat berilgan rasm formatlari yuklanishi mumkin (jpg, jpeg, png, webp).")
                    return redirect('accounts:profile')
                elif avatar_file.size > MAX_AVATAR_SIZE_BYTES:
                    messages.error(request, "Rasm hajmi 2 MB dan oshmasligi kerak.")
                    return redirect('accounts:profile')
                else:
                    user.avatar = avatar_file
            user.save()
            messages.success(request, "Profil ma'lumotlari yangilandi.")
        elif action == 'change_password':
            old_pass = request.POST.get('old_password', '')
            new_pass = request.POST.get('new_password', '')
            confirm_pass = request.POST.get('confirm_password', '')

            if confirm_pass and new_pass != confirm_pass:
                messages.error(request, "Yangi parol va uning tasdig'i bir-biriga mos kelmadi.")
            elif len(new_pass) > 128:
                messages.error(request, "Parol juda uzun (maksimal 128 ta belgi).")
            elif user.check_password(old_pass):
                if len(new_pass) >= 6:
                    user.set_password(new_pass)
                    user.save()
                    login(request, user)  # Keep logged in
                    messages.success(request, "Parol muvaffaqiyatli almashtirildi.")
                else:
                    messages.error(request, "Yangi parol kamida 6 belgidan iborat bo'lishi kerak.")
            else:
                messages.error(request, "Eski parol noto'g'ri kiritildi.")
        elif action == 'toggle_leaderboard':
            user.hide_from_leaderboard = request.POST.get('hide_from_leaderboard') == 'on'
            user.save(update_fields=['hide_from_leaderboard'])
            messages.success(request, "Faollar jadvali sozlamasi saqlandi.")

        return redirect('accounts:profile')

    devices = UserDevice.objects.filter(user=user)
    current_session_key = request.session.session_key

    context = {
        'user': user,
        'devices': devices,
        'current_session_key': current_session_key,
    }
    return render(request, 'accounts/profile.html', context)


@login_required
def remove_device_view(request, device_id):
    if request.method == 'POST':
        device = get_object_or_404(UserDevice, id=device_id, user=request.user)
        device.delete()
        messages.success(request, f"'{device.device_name}' qurilmasi muvaffaqiyatli chiqarildi.")
    return redirect('accounts:profile')
