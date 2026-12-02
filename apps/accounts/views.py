import os
import re
from pathlib import Path
from datetime import timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.conf import settings
from django.contrib import messages
from django.utils import timezone
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from .models import User, UserDevice, Badge, UserBadge, DailyActivity
from .gamification import touch_daily_activity, refresh_badges
from . import throttle
from apps.courses.models import (
    Book, Chapter, Material, LearningPath, ContentStatus,
    UserChapterProgress, UserMaterialProgress, AssignmentSubmission
)
from apps.courses.services import is_step_completed_by_user
from apps.results.models import UserTaskProgress, Submission

ALLOWED_AVATAR_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_AVATAR_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB
PHONE_REGEX = re.compile(r'^\+998\d{9}$')
TELEGRAM_REGEX = re.compile(r'^[a-zA-Z0-9_]{5,32}$')


def sanitize_redirect_url(url: str, request) -> str:
    if not url:
        return 'accounts:cabinet'
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return url
    return 'accounts:cabinet'


def normalize_phone(phone_raw: str):
    r"""
    Telefon raqamini formatlaydi va ^\+998\d{9}$ qoidasi bo'yicha tekshiradi.
    Bo'sh joy, '-', '(', ')' belgilariga ruxsat beradi; harf yoki emoji bo'lsa None qaytaradi.
    Shuningdek +998000000000 kabi aniq noto'g'ri raqamlarni rad etadi.
    """
    if not phone_raw:
        return None
    cleaned = phone_raw.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    # Faqat '+' va ASCII raqamlardan iborat bo'lishi shart (emoji va harflar rad etiladi)
    if not re.match(r'^\+?[0-9]+$', cleaned):
        return None
    if cleaned.startswith("998") and not cleaned.startswith("+998") and len(cleaned) == 12:
        cleaned = "+" + cleaned
    elif not cleaned.startswith("+") and len(cleaned) == 9:
        cleaned = "+998" + cleaned

    if not PHONE_REGEX.match(cleaned):
        return None

    # +99800... yoki oxirgi 7 ta raqami 0000000 bo'lgan soxta raqamlarni rad etish
    subscriber_part = cleaned[4:]  # 9 ta raqam: XXYYYYYYY
    if subscriber_part.startswith("00") or subscriber_part[2:] == "0000000":
        return None

    return cleaned


def describe_device(user_agent: str) -> str:
    """Brauzer va operatsion tizimni oddiy, tushunarli nom bilan ifodalaydi."""
    ua = user_agent or ''
    browser = 'Brauzer'
    for marker, name in (('Edg/', 'Edge'), ('OPR/', 'Opera'), ('YaBrowser', 'Yandex'), ('Chrome/', 'Chrome'),
                         ('Firefox/', 'Firefox'), ('Safari/', 'Safari')):
        if marker in ua:
            browser = name
            break
    osname = ''
    for marker, name in (('Android', 'Android'), ('iPhone', 'iOS'), ('iPad', 'iOS'), ('Windows', 'Windows'),
                         ('Mac OS', 'macOS'), ('Linux', 'Linux')):
        if marker in ua:
            osname = name
            break
    return f"{browser} · {osname}" if osname else browser


def enforce_device_limit(user, current_session_key: str, device_name: str, ip: str, user_agent: str):
    """
    Foydalanuvchi qurilmasini saqlaydi.
    Oddiy talabalar uchun faol qurilmalar soni MAX_ACTIVE_DEVICES (standart: 2) dan oshsa,
    eng eski qurilma(lar) va ularga mos Django Session yozuvlarini o'chiradi.
    Admin/o'qituvchilarga cheklov qo'llanilmaydi.
    """
    if not current_session_key:
        return
    UserDevice.objects.update_or_create(
        session_key=current_session_key,
        defaults={
            'user': user,
            'device_name': device_name,
            'ip_address': ip,
            'user_agent': (user_agent or '')[:250],
        }
    )
    if getattr(user, 'is_admin_user', False):
        return

    max_devices = getattr(settings, 'MAX_ACTIVE_DEVICES', 2)
    devices = list(UserDevice.objects.filter(user=user).order_by('-last_active', '-id'))
    if len(devices) > max_devices:
        stale_devices = devices[max_devices:]
        stale_session_keys = [d.session_key for d in stale_devices if d.session_key]
        stale_ids = [d.id for d in stale_devices]
        if stale_session_keys:
            Session.objects.filter(session_key__in=stale_session_keys).delete()
        UserDevice.objects.filter(id__in=stale_ids).delete()


def clean_login_phone(phone_raw: str) -> str:
    """Kirish formasi uchun raqamni me'yorlaydi (+998000000000 admin loginini ham qo'llab-quvvatlaydi)."""
    if not phone_raw:
        return ''
    norm = normalize_phone(phone_raw)
    if norm:
        return norm
    cleaned = phone_raw.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if re.match(r'^998\d{9}$', cleaned):
        return '+' + cleaned
    if re.match(r'^\d{9}$', cleaned):
        return '+998' + cleaned
    return cleaned


def login_view(request):
    if request.user.is_authenticated:
        raw_next = request.GET.get('next') or request.GET.get('keyin') or ''
        if not raw_next and getattr(request.user, 'is_admin_user', False):
            return redirect('admin_panel:dashboard')
        return redirect(sanitize_redirect_url(raw_next, request))

    if request.method == 'POST':
        phone_raw = request.POST.get('phone', '')
        password = request.POST.get('password', '')
        raw_next = request.POST.get('next') or request.GET.get('next') or request.GET.get('keyin') or ''
        next_url = sanitize_redirect_url(raw_next, request)

        auth_phone = clean_login_phone(phone_raw)

        # Brute-force himoyasi: IP va telefon raqami bo'yicha alohida limit
        limit = getattr(settings, 'LOGIN_RATE_LIMIT', 8)
        ip_key, phone_key = throttle.client_ip(request), auth_phone[:32]
        if not throttle.hit('login-ip', ip_key, limit * 3, 600) or not throttle.hit('login-phone', phone_key, limit, 600):
            wait = max(throttle.retry_after('login-phone', phone_key, 600), 60) // 60
            messages.error(request, f"Juda ko'p muvaffaqiyatsiz urinish. Taxminan {wait} daqiqadan keyin qayta urinib ko'ring.")
            return render(request, 'accounts/login.html', {'phone': phone_raw, 'next': next_url}, status=429)

        user = authenticate(request, username=auth_phone, password=password)

        if user is not None:
            if not user.is_active:
                messages.error(request, "Hisobingiz faol emas. Administratorga murojaat qiling.")
                return render(request, 'accounts/login.html', {'phone': phone_raw, 'next': next_url})

            login(request, user)
            throttle.reset('login-phone', phone_key)

            user_agent = request.META.get('HTTP_USER_AGENT', '')
            enforce_device_limit(user, request.session.session_key, describe_device(user_agent),
                                 request.META.get('REMOTE_ADDR'), user_agent)
            touch_daily_activity(user)
            if not raw_next and getattr(user, 'is_admin_user', False):
                return redirect('admin_panel:dashboard')
            return redirect(next_url)
        else:
            messages.error(request, "Telefon raqami yoki parol noto'g'ri kiritildi.")
            return render(request, 'accounts/login.html', {'phone': phone_raw, 'next': next_url})

    next_url = request.GET.get('next') or request.GET.get('keyin') or ''
    return render(request, 'accounts/login.html', {'next': next_url})


def register_view(request):
    """Talabalar uchun yangi hisob ochish (Ro'yxatdan o'tish)"""
    if request.user.is_authenticated:
        raw_next = request.GET.get('next') or request.GET.get('keyin') or ''
        return redirect(sanitize_redirect_url(raw_next, request))

    if request.method == 'POST':
        raw_full_name = request.POST.get('full_name', '')
        full_name = raw_full_name.strip()
        phone_raw = request.POST.get('phone', '').strip()
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')
        raw_next = request.POST.get('next') or request.GET.get('next') or request.GET.get('keyin') or ''
        next_url = sanitize_redirect_url(raw_next, request)

        phone = normalize_phone(phone_raw)
        form_ctx = {'full_name': full_name[:150], 'phone': phone_raw, 'next': next_url}

        if not throttle.hit('register-ip', throttle.client_ip(request), 10, 3600):
            messages.error(request, "Bu tarmoqdan juda ko'p ro'yxatdan o'tish urinishi bo'ldi. Keyinroq urinib ko'ring.")
            return render(request, 'accounts/register.html', form_ctx, status=429)

        if not full_name:
            messages.error(request, "Ism va familiyangizni kiritishingiz shart.")
            return render(request, 'accounts/register.html', form_ctx)

        if len(full_name) > 150:
            messages.error(request, "Ism va familiya 150 ta belgidan oshmasligi kerak.")
            return render(request, 'accounts/register.html', form_ctx)

        if not phone:
            messages.error(request, "Telefon raqamingizni to'g'ri formatda kiriting (masalan: +998901234567).")
            return render(request, 'accounts/register.html', form_ctx)

        if User.objects.filter(phone=phone).exists():
            messages.error(request, "Ushbu telefon raqami orqali allaqachon ro'yxatdan o'tilgan. Iltimos, Kirish bo'limidan foydalaning.")
            return render(request, 'accounts/register.html', form_ctx)

        if not password or not password.strip() or len(password.strip()) < 6:
            messages.error(request, "Parol bo'sh joylardan iborat bo'lmasligi va kamida 6 ta belgidan iborat bo'lishi kerak.")
            return render(request, 'accounts/register.html', form_ctx)

        if len(password) > 128:
            messages.error(request, "Parol juda uzun (maksimal 128 ta belgi).")
            return render(request, 'accounts/register.html', form_ctx)

        if password != confirm_password:
            messages.error(request, "Kiritilgan parollar bir-biriga mos kelmadi.")
            return render(request, 'accounts/register.html', form_ctx)

        try:
            validate_password(password)
        except ValidationError:
            messages.error(request, "Parol kamida 6 ta belgidan iborat bo'lishi kerak.")
            return render(request, 'accounts/register.html', form_ctx)

        user = User.objects.create_user(
            phone=phone,
            password=password,
            full_name=full_name,
            role=User.Role.STUDENT,
            streak_days=1,
            last_activity_date=timezone.now().date()
        )
        login(request, user)

        user_agent = request.META.get('HTTP_USER_AGENT', '')
        enforce_device_limit(user, request.session.session_key, describe_device(user_agent),
                             request.META.get('REMOTE_ADDR'), user_agent)

        messages.success(request, f"Xush kelibsiz, {user.full_name}! Ro'yxatdan muvaffaqiyatli o'tdingiz.")
        return redirect(next_url)

    next_url = request.GET.get('next') or request.GET.get('keyin') or ''
    return render(request, 'accounts/register.html', {'next': next_url})


def logout_view(request):
    """Faqat POST so'rovi orqali tizimdan chiqaradi. GET so'rovi kelsa sessiyani uzmasdan bosh sahifaga qaytaradi."""
    if request.method != 'POST':
        return redirect('courses:catalog')
    if request.user.is_authenticated and request.session.session_key:
        UserDevice.objects.filter(session_key=request.session.session_key).delete()
    logout(request)
    messages.info(request, "Tizimdan muvaffaqiyatli chiqdingiz.")
    return redirect('courses:catalog')


@login_required
def cabinet_view(request):
    user = request.user
    refresh_badges(user)

    # 1. Oxirgi ochilgan bob yoki material ("Davom ettirish" kartasi)
    last_ch_prog = UserChapterProgress.objects.filter(
        user=user, chapter__status=ContentStatus.PUBLISHED, chapter__book__status=ContentStatus.PUBLISHED
    ).select_related('chapter', 'chapter__book', 'chapter__book__section').order_by('-last_read_at').first()

    last_mat_prog = UserMaterialProgress.objects.filter(
        user=user, material__status=ContentStatus.PUBLISHED, material__book__status=ContentStatus.PUBLISHED
    ).select_related('material', 'material__book', 'material__book__section').order_by('-last_read_at').first()

    last_resume = None
    if last_ch_prog and last_mat_prog:
        if (last_mat_prog.last_read_at or timezone.now()) > (last_ch_prog.last_read_at or timezone.now()):
            last_resume = {
                'type': 'material',
                'book': last_mat_prog.material.book,
                'title': last_mat_prog.material.title,
                'subtitle': last_mat_prog.material.get_material_type_display(),
                'last_read_at': last_mat_prog.last_read_at,
                'percent': max(last_mat_prog.max_scroll_percent, last_mat_prog.video_watch_percent),
                'url': f"/material/{last_mat_prog.material.book.slug}/{last_mat_prog.material.slug}/",
            }
        else:
            last_resume = {
                'type': 'chapter',
                'book': last_ch_prog.chapter.book,
                'title': f"{last_ch_prog.chapter.chapter_number}-bob: {last_ch_prog.chapter.title}",
                'subtitle': "Kitob bobi",
                'last_read_at': last_ch_prog.last_read_at,
                'percent': last_ch_prog.max_scroll_percent,
                'url': f"/oqish/{last_ch_prog.chapter.book.slug}/{last_ch_prog.chapter.slug}/",
            }
    elif last_ch_prog:
        last_resume = {
            'type': 'chapter',
            'book': last_ch_prog.chapter.book,
            'title': f"{last_ch_prog.chapter.chapter_number}-bob: {last_ch_prog.chapter.title}",
            'subtitle': "Kitob bobi",
            'last_read_at': last_ch_prog.last_read_at,
            'percent': last_ch_prog.max_scroll_percent,
            'url': f"/oqish/{last_ch_prog.chapter.book.slug}/{last_ch_prog.chapter.slug}/",
        }
    elif last_mat_prog:
        last_resume = {
            'type': 'material',
            'book': last_mat_prog.material.book,
            'title': last_mat_prog.material.title,
            'subtitle': last_mat_prog.material.get_material_type_display(),
            'last_read_at': last_mat_prog.last_read_at,
            'percent': max(last_mat_prog.max_scroll_percent, last_mat_prog.video_watch_percent),
            'url': f"/material/{last_mat_prog.material.book.slug}/{last_mat_prog.material.slug}/",
        }

    # 2. Kitoblar bo'yicha real progress (nashr qilingan boblar + materiallar)
    completed_ch_ids = set(UserChapterProgress.objects.filter(user=user, is_completed=True).values_list('chapter_id', flat=True))
    completed_mat_ids = set(UserMaterialProgress.objects.filter(user=user, is_completed=True).values_list('material_id', flat=True))

    books = Book.objects.filter(status=ContentStatus.PUBLISHED).select_related('section', 'language').prefetch_related('chapters', 'materials')
    books_data = []
    for b in books:
        pub_chs = [c for c in b.chapters.all() if c.status == ContentStatus.PUBLISHED]
        pub_mats = [m for m in b.materials.all() if m.status == ContentStatus.PUBLISHED]
        total_items = len(pub_chs) + len(pub_mats)
        done_items = sum(1 for c in pub_chs if c.id in completed_ch_ids) + sum(1 for m in pub_mats if m.id in completed_mat_ids)
        percent = int((done_items / total_items * 100)) if total_items > 0 else 0
        first_ch = pub_chs[0] if pub_chs else None
        first_mat = pub_mats[0] if pub_mats else None
        open_url = (
            f"/oqish/{b.slug}/{first_ch.slug}/" if first_ch
            else (f"/material/{b.slug}/{first_mat.slug}/" if first_mat else "")
        )
        books_data.append({
            'book': b,
            'total_chapters': len(pub_chs),
            'total_materials': len(pub_mats),
            'total_items': total_items,
            'read_items': done_items,
            'read_chapters': sum(1 for c in pub_chs if c.id in completed_ch_ids),
            'percent': percent,
            'open_url': open_url,
        })

    # 2.5. O'quv yo'llari (Learning Paths) progressi
    published_paths = LearningPath.objects.filter(
        status=ContentStatus.PUBLISHED, is_active=True
    ).select_related('language', 'section').prefetch_related(
        'steps__book', 'steps__material', 'steps__lab_task', 'steps__assignment'
    ).order_by('order', 'id')
    paths_summary = []
    for lp in published_paths:
        steps = list(lp.steps.all())
        total_s = len(steps)
        done_s = sum(1 for st in steps if is_step_completed_by_user(user, st))
        pct = int((done_s / total_s) * 100) if total_s > 0 else 0
        paths_summary.append({
            'path': lp,
            'total_steps': total_s,
            'completed_steps': done_s,
            'percent': pct,
        })

    # 3. Nishonlar (Badges — progress foizi 100% dan oshmasligi kafolatlangan)
    all_badges = Badge.objects.all().order_by('id')
    user_badges_dict = {ub.badge_id: ub for ub in UserBadge.objects.filter(user=user)}
    badges_list = []
    for bg in all_badges:
        ub = user_badges_dict.get(bg.id)
        prog_val = ub.current_progress if ub else 0
        target_val = bg.target_count or 1
        pct_val = min(100, int((prog_val / target_val) * 100))
        badges_list.append({
            'badge': bg,
            'is_unlocked': ub.is_unlocked if ub else False,
            'progress': prog_val,
            'target': target_val,
            'percent': pct_val,
        })
    unlocked_badges_count = sum(1 for b in badges_list if b['is_unlocked'])

    # 4. Yechilgan laboratoriyalar va topshirilgan vazifalar
    solved_labs_count = UserTaskProgress.objects.filter(user=user, is_solved=True).count()
    passed_assignments_count = AssignmentSubmission.objects.filter(user=user, is_passed=True).values('assignment_id').distinct().count()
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
        'last_progress': last_ch_prog,
        'last_resume': last_resume,
        'books_data': books_data,
        'paths_summary': paths_summary,
        'badges_list': badges_list,
        'unlocked_badges_count': unlocked_badges_count,
        'total_badges_count': len(all_badges),
        'solved_labs_count': solved_labs_count,
        'passed_assignments_count': passed_assignments_count,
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
            raw_full_name = request.POST.get('full_name', '')
            clean_name = raw_full_name.strip()
            if not clean_name:
                messages.error(request, "Ism va familiya bo'sh bo'lishi mumkin emas.")
                return redirect('accounts:profile')
            if len(clean_name) > 150:
                messages.error(request, "Ism va familiya 150 ta belgidan oshmasligi kerak.")
                return redirect('accounts:profile')

            raw_tg = request.POST.get('telegram', '').strip()
            if raw_tg.startswith('@'):
                raw_tg = raw_tg[1:].strip()
            if raw_tg and not TELEGRAM_REGEX.match(raw_tg):
                messages.error(request, "Telegram foydalanuvchi nomi faqat lotin harflari, raqamlar va '_' belgisidan (5–32 ta belgi) iborat bo'lishi kerak.")
                return redirect('accounts:profile')

            user.full_name = clean_name
            user.telegram = raw_tg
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
            elif not new_pass or not new_pass.strip() or len(new_pass.strip()) < 6:
                messages.error(request, "Yangi parol bo'sh joylardan iborat bo'lmasligi va kamida 6 belgidan iborat bo'lishi kerak.")
            elif user.check_password(old_pass):
                try:
                    validate_password(new_pass, user=user)
                except ValidationError:
                    messages.error(request, "Yangi parol kamida 6 belgidan iborat bo'lishi kerak.")
                    return redirect('accounts:profile')
                user.set_password(new_pass)
                user.save()
                # Joriy sessiyani saqlab, boshqa barcha qurilmalardagi sessiyalarni yopamiz
                update_session_auth_hash(request, user)
                current_key = request.session.session_key
                other_keys = list(UserDevice.objects.filter(user=user).exclude(session_key=current_key)
                                  .values_list('session_key', flat=True))
                Session.objects.filter(session_key__in=[k for k in other_keys if k]).delete()
                UserDevice.objects.filter(user=user).exclude(session_key=current_key).delete()
                messages.success(request, "Parol almashtirildi. Boshqa qurilmalardagi sessiyalar yopildi.")
            else:
                messages.error(request, "Eski parol noto'g'ri kiritildi.")
        elif action == 'toggle_leaderboard':
            user.hide_from_leaderboard = request.POST.get('hide_from_leaderboard') == 'on'
            user.save(update_fields=['hide_from_leaderboard'])
            messages.success(request, "Faollar jadvali sozlamasi saqlandi.")

        return redirect('accounts:profile')

    # Muddati o'tgan yoki o'chirilgan sessiyalarga tegishli qurilmalarni tozalab, haqiqiy faol qurilmalarni ko'rsatish
    user_devices = list(UserDevice.objects.filter(user=user))
    active_sess_keys = set(
        Session.objects.filter(
            session_key__in=[d.session_key for d in user_devices if d.session_key],
            expire_date__gte=timezone.now()
        ).values_list('session_key', flat=True)
    )
    current_session_key = request.session.session_key
    if current_session_key:
        active_sess_keys.add(current_session_key)
    stale_dev_ids = [d.id for d in user_devices if d.session_key and d.session_key not in active_sess_keys]
    if stale_dev_ids:
        UserDevice.objects.filter(id__in=stale_dev_ids).delete()

    devices = UserDevice.objects.filter(user=user)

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
        if device.session_key:
            Session.objects.filter(session_key=device.session_key).delete()
        device.delete()
        messages.success(request, f"'{device.device_name}' qurilmasi muvaffaqiyatli chiqarildi.")
    return redirect('accounts:profile')
