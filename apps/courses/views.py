import json
from urllib.parse import quote
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponse
from django.db.models import Q, Prefetch, F, Max, Count
from django.utils import timezone
from django.conf import settings
from django.contrib import messages
from .models import (
    Section, Course, Book, Chapter, Material, MaterialType,
    LearningPath, LearningPathStep, UserChapterProgress, UserMaterialProgress, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, AssignmentType, SubmissionFormat,
    AssignmentStart, ChapterExerciseAnswer,
)
from .services import (
    get_video_embed_url, convert_docx_to_html, convert_pptx_to_slides,
    is_book_completed_by_user, is_step_completed_by_user, check_lab_or_assignment_lock
)
from apps.laboratory.models import LabTask, LabLanguage
from apps.accounts.models import User, DailyActivity, Badge, UserBadge
from apps.accounts.gamification import award_xp, refresh_badges
from apps.accounts import throttle
from apps.sandbox.grading import TestSpec, grade_against_tests

def catalog_view(request):
    """
    Kitoblar katalogi. Mehmonlarga ham to'liq ochiq.
    Faqat nashr qilingan (PUBLISHED) kitoblar va bo'limlarni ko'rsatadi.
    Dasturlash tili va qidiruv bo'yicha filtrlash hamda talabaning o'zlashtirish foizini ko'rsatadi.
    """
    lang_filter = request.GET.get('til', '').strip().lower()
    q = request.GET.get('q', '').strip()

    books_qs = Book.objects.filter(status=ContentStatus.PUBLISHED).select_related('language', 'section')
    if lang_filter:
        books_qs = books_qs.filter(Q(language__code__iexact=lang_filter) | Q(section__execution_language_hint__iexact=lang_filter))
    if q:
        books_qs = books_qs.filter(
            Q(title__icontains=q) | Q(description__icontains=q) | Q(author__icontains=q)
        )

    published_books = books_qs.prefetch_related(
        Prefetch('chapters', queryset=Chapter.objects.filter(status=ContentStatus.PUBLISHED).order_by('order', 'chapter_number')),
        Prefetch('materials', queryset=Material.objects.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id')),
        Prefetch('lab_tasks', queryset=LabTask.objects.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id')),
        Prefetch('assignments', queryset=Assignment.objects.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id')),
    ).order_by('order', 'title')

    sections = Section.objects.filter(is_active=True).prefetch_related(
        Prefetch('books', queryset=published_books)
    ).order_by('order', 'name')

    # Agar filtr tanlangan bo'lsa, faqat mos kitoblari bor bo'limlarni ko'rsatamiz
    if lang_filter or q:
        sections = [s for s in sections if s.books.all()]

    # Talaba uchun har bir kitob bo'yicha o'zlashtirish foizi
    book_progress_map = {}
    if request.user.is_authenticated and not getattr(request.user, 'is_admin_user', False):
        completed_ch_ids = set(
            UserChapterProgress.objects.filter(user=request.user, is_completed=True).values_list('chapter_id', flat=True)
        )
        completed_mat_ids = set(
            UserMaterialProgress.objects.filter(user=request.user, is_completed=True).values_list('material_id', flat=True)
        )
        for sec in sections:
            for b in sec.books.all():
                ch_list = list(b.chapters.all())
                mat_list = list(b.materials.all())
                total_items = len(ch_list) + len(mat_list)
                done_items = sum(1 for c in ch_list if c.id in completed_ch_ids) + sum(1 for m in mat_list if m.id in completed_mat_ids)
                pct = int((done_items / total_items) * 100) if total_items > 0 else 0
                book_progress_map[b.id] = {'done': done_items, 'total': total_items, 'percent': pct}

    total_books = Book.objects.filter(status=ContentStatus.PUBLISHED).count()
    total_chapters = Chapter.objects.filter(status=ContentStatus.PUBLISHED).count()
    total_materials = Material.objects.filter(status=ContentStatus.PUBLISHED).count()
    total_labs = LabTask.objects.filter(status=ContentStatus.PUBLISHED).count()
    total_assignments = Assignment.objects.filter(status=ContentStatus.PUBLISHED).count()
    featured_paths = list(
        LearningPath.objects.filter(status=ContentStatus.PUBLISHED)
        .select_related('language')
        .annotate(steps_count=Count('steps'))
        .order_by('order', 'id')[:3]
    )
    languages = LabLanguage.objects.all().order_by('order', 'name')

    context = {
        'sections': sections,
        'languages': languages,
        'current_lang': lang_filter,
        'q': q,
        'book_progress_map': book_progress_map,
        'total_books': total_books,
        'total_chapters': total_chapters,
        'total_materials': total_materials,
        'total_labs': total_labs,
        'total_assignments': total_assignments,
        'featured_paths': featured_paths,
    }
    return render(request, 'courses/catalog.html', context)


def chapter_read_view(request, book_slug, chapter_slug):
    """
    Bob o'qish sahifasi.
    Ochiq kitoblar/boblar mehmonga ham ko'rinadi.
    Yopiq kitoblar esa login talab qiladi.
    Bob ochilishi bilan 'tugatilgan' deb belgilanmaydi — haqiqiy skroll (>=90%)
    va faol o'qish vaqti /api/oqish-yurak-urishi/ orqali qayd etiladi.
    """
    book = get_object_or_404(Book, slug=book_slug, status=ContentStatus.PUBLISHED)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug, status=ContentStatus.PUBLISHED)

    # Kirish ruxsatini tekshirish
    if not book.is_public_free and not chapter.is_free_preview and not request.user.is_authenticated:
        return redirect(f"/kirish/?next={quote(request.path)}")

    # Agar talaba kirgan bo'lsa (va o'qituvchi/admin yoki sinov rejimida bo'lmasa), o'qish progressini boshlash
    is_admin_or_preview = request.user.is_authenticated and (
        getattr(request.user, 'is_admin_user', False) or bool(request.session.get('teacher_preview_mode', False))
    )
    user_progress = None
    if request.user.is_authenticated and not is_admin_or_preview:
        user = request.user
        progress, _ = UserChapterProgress.objects.get_or_create(
            user=user,
            chapter=chapter,
            defaults={'is_completed': False, 'reading_seconds': 0, 'max_scroll_percent': 0}
        )
        user_progress = progress
        today = timezone.now().date()
        DailyActivity.objects.get_or_create(user=user, date=today)

    # Next / Previous chapters
    all_chapters = list(book.chapters.filter(status=ContentStatus.PUBLISHED).order_by('order', 'chapter_number'))
    all_materials = list(book.materials.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_labs = list(book.lab_tasks.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_assignments = list(book.assignments.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_completed, book_lock_reason = is_book_completed_by_user(request.user, book)

    curr_idx = -1
    for i, ch in enumerate(all_chapters):
        if ch.id == chapter.id:
            curr_idx = i
            break

    prev_chapter = all_chapters[curr_idx - 1] if curr_idx > 0 else None
    next_chapter = all_chapters[curr_idx + 1] if (curr_idx != -1 and curr_idx < len(all_chapters) - 1) else None

    # Bog'liq laboratoriya mashqi
    related_lab = LabTask.objects.filter(chapter=chapter, status=ContentStatus.PUBLISHED).first()

    context = {
        'book': book,
        'chapter': chapter,
        'all_chapters': all_chapters,
        'all_materials': all_materials,
        'book_labs': book_labs,
        'book_assignments': book_assignments,
        'book_completed': book_completed,
        'book_lock_reason': book_lock_reason,
        'user_progress': user_progress,
        'prev_chapter': prev_chapter,
        'next_chapter': next_chapter,
        'related_lab': related_lab,
    }
    return render(request, 'courses/chapter_read.html', context)


def min_reading_seconds(word_count: int) -> int:
    """Bobni haqiqatan o'qiganini tasdiqlash uchun minimal faol vaqt (250 so'z/daqiqa tezlikning ~30%)."""
    expected = (word_count or 0) / 250 * 60
    return int(max(15, min(180, expected * 0.3)))


def _check_reading_badge(user, badge_slug, current_count, target_count):
    try:
        badge = Badge.objects.filter(slug=badge_slug).first()
        if badge:
            ub, _ = UserBadge.objects.get_or_create(user=user, badge=badge)
            ub.current_progress = current_count
            if current_count >= target_count and not ub.is_unlocked:
                ub.is_unlocked = True
                ub.unlocked_at = timezone.now()
            ub.save()
    except Exception:
        pass


@ensure_csrf_cookie
def material_read_view(request, book_slug, material_slug):
    """
    2-ish va 3-ish: Kitobga qo'shilgan turli formatdagi o'quv materiallarini
    (PDF, Word .docx, PowerPoint .pptx, HTML, Video, Matn, Boshqa fayl) ko'rish
    hamda o'qish vaqti va skroll/video foizini kuzatish sahifasi.
    """
    user = request.user
    is_admin = user.is_authenticated and getattr(user, 'is_admin_user', False)
    if is_admin:
        book = get_object_or_404(Book, slug=book_slug)
        material = get_object_or_404(Material, book=book, slug=material_slug)
    else:
        book = get_object_or_404(Book, slug=book_slug, status=ContentStatus.PUBLISHED)
        material = get_object_or_404(Material, book=book, slug=material_slug, status=ContentStatus.PUBLISHED)

    if not book.is_public_free and not user.is_authenticated:
        return redirect(f"/kirish/?next={quote(request.path)}")

    # 5-ish: Agar material ketma-ket rejimi (enforce_sequential=True) yoqilgan O'quv yo'lida bo'lsa,
    # undan oldingi qadamlar tugatilganligini tekshirish
    if not is_admin:
        seq_steps = LearningPathStep.objects.filter(
            material=material,
            path__status=ContentStatus.PUBLISHED,
            path__is_active=True,
            path__enforce_sequential=True
        ).select_related('path')
        for sstep in seq_steps:
            prev_steps = LearningPathStep.objects.filter(
                path=sstep.path, is_required=True, order__lt=sstep.order
            ).order_by('order', 'id')
            for pstep in prev_steps:
                if not is_step_completed_by_user(user, pstep):
                    p_label = pstep.title or (pstep.book.title if pstep.book else (pstep.material.title if pstep.material else "Oldingi qadam"))
                    return render(request, 'laboratory/lab_locked.html', {
                        'lock_reason': f"«{sstep.path.title}» o'quv yo'lida ketma-ket o'qish rejimi yoqilgan. Avval «{p_label}» qadamini tugating!",
                        'blocking_book': pstep.book or book,
                    }, status=403)

    is_admin_or_preview = is_admin or bool(request.session.get('teacher_preview_mode', False))
    user_mat_progress = None
    if user.is_authenticated and not is_admin_or_preview:
        user_mat_progress, _ = UserMaterialProgress.objects.get_or_create(
            user=user,
            material=material,
            defaults={'active_seconds': 0, 'max_scroll_percent': 0, 'is_completed': False}
        )

    # Material formatiga qarab ko'rsatish ma'lumotlarini tayyorlash
    docx_html = None
    pptx_slides = None
    conversion_error = None
    video_embed_url = None

    if material.material_type == MaterialType.DOCX and material.file:
        try:
            docx_html, conversion_error = convert_docx_to_html(material.file.path)
        except Exception as e:
            conversion_error = str(e)
    elif material.material_type == MaterialType.PPTX and material.file:
        try:
            import os as _os
            key = f"{material.id}-{int(_os.path.getmtime(material.file.path))}"
            pptx_slides, conversion_error = convert_pptx_to_slides(
                material.file.path,
                cache_dir=_os.path.join(settings.MEDIA_ROOT, 'pptx_cache', key),
                cache_url=f"{settings.MEDIA_URL.rstrip('/')}/pptx_cache/{key}")
        except Exception as e:
            conversion_error = str(e)
    elif material.material_type == MaterialType.VIDEO and material.external_url:
        video_embed_url = get_video_embed_url(material.external_url)

    all_chapters = list(book.chapters.filter(status=ContentStatus.PUBLISHED).order_by('order', 'chapter_number'))
    all_materials = list(book.materials.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_labs = list(book.lab_tasks.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_assignments = list(book.assignments.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id'))
    book_completed, book_lock_reason = is_book_completed_by_user(user, book)

    prev_material = None
    next_material = None
    for idx, m in enumerate(all_materials):
        if m.id == material.id:
            if idx > 0:
                prev_material = all_materials[idx - 1]
            if idx < len(all_materials) - 1:
                next_material = all_materials[idx + 1]
            break

    context = {
        'book': book,
        'material': material,
        'user_mat_progress': user_mat_progress,
        'user_progress': user_mat_progress,
        'prev_material': prev_material,
        'next_material': next_material,
        'docx_html': docx_html,
        'pptx_slides': pptx_slides,
        'conversion_error': conversion_error,
        'video_embed_url': video_embed_url,
        'all_chapters': all_chapters,
        'all_materials': all_materials,
        'book_labs': book_labs,
        'book_assignments': book_assignments,
        'book_completed': book_completed,
        'book_lock_reason': book_lock_reason,
        'completion_threshold': getattr(settings, 'MATERIAL_COMPLETION_THRESHOLD', 90),
    }
    return render(request, 'courses/material_read.html', context)


def material_html_iframe_view(request, book_slug, material_slug):
    """
    HTML turidagi materialni sandbox iframe ichida xavfsiz ko'rsatish uchun
    xom HTML tarkibini Content-Security-Policy bilan qaytaradi.
    """
    user = request.user
    if user.is_authenticated and getattr(user, 'is_admin_user', False):
        book = get_object_or_404(Book, slug=book_slug)
        material = get_object_or_404(Material, book=book, slug=material_slug)
    else:
        book = get_object_or_404(Book, slug=book_slug, status=ContentStatus.PUBLISHED)
        material = get_object_or_404(Material, book=book, slug=material_slug, status=ContentStatus.PUBLISHED)
        if not book.is_public_free and not user.is_authenticated:
            return HttpResponse(status=403)
    html_body = material.text_content or ""
    if not html_body and material.file:
        try:
            with open(material.file.path, 'r', encoding='utf-8', errors='replace') as f:
                html_body = f.read()
        except Exception:
            html_body = "<p>HTML faylni o'qib bo'lmadi.</p>"

    resp = HttpResponse(html_body, content_type='text/html; charset=utf-8')
    # Interaktiv darsliklar uchun skriptlarga ruxsat, LEKIN allow-same-origin YO'Q: sahifa "noma'lum"
    # (opaque) originda ishlaydi — sayt cookie/sessiyasiga, API'ga va ota sahifaga kira olmaydi.
    # Tarmoqqa so'rov (fetch/XHR) ham yopiq.
    resp['Content-Security-Policy'] = ("default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net; "
                                       "style-src 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
                                       "img-src data: blob: https:; media-src data: blob: https:; "
                                       "font-src data: https://cdn.jsdelivr.net https://fonts.gstatic.com; connect-src 'none'; "
                                       "form-action 'none'; frame-ancestors 'self'; "
                                       "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox")
    resp['Cross-Origin-Resource-Policy'] = 'same-origin'
    resp['X-Frame-Options'] = 'SAMEORIGIN'
    return resp


@login_required
def reading_heartbeat_api(request):
    """
    3-ish: Talabaning bob yoki materialni o'qish vaqti, skroll foizi va video foizini
    har 10-15 soniyada (yoki sendBeacon orqali) qabul qiluvchi himoyalangan API.
    POST /api/oqish-yurak-urishi/
    """
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': "Faqat POST so'rovi qabul qilinadi."}, status=400)

    user = request.user
    is_admin_or_preview = getattr(user, 'is_admin_user', False) or bool(request.session.get('teacher_preview_mode', False))

    ctype = (request.content_type or '').lower()
    try:
        if ctype in ('multipart/form-data', 'application/x-www-form-urlencoded'):
            # sendBeacon FormData yuboradi (CSRF token forma maydonida keladi)
            data = request.POST
        else:
            data = json.loads((request.body or b'{}').decode('utf-8'))
            if not isinstance(data, dict):
                raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': "JSON formati noto'g'ri."}, status=400)

    item_type = str(data.get('item_type', 'material')).strip()
    item_id = data.get('item_id')
    if not item_id or not str(item_id).isdigit():
        return JsonResponse({'ok': False, 'error': "Material identifikatori noto'g'ri."}, status=400)

    try:
        raw_seconds = int(data.get('active_seconds_delta', data.get('delta_seconds', 0)))
        raw_scroll = int(data.get('scroll_percent', 0))
        raw_video = int(data.get('video_percent', 0))
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'error': "Raqamli ko'rsatkichlar noto'g'ri."}, status=400)

    # Server validatsiyasi: talaba soxta foiz (>100 yoki <0) yoki soxta katta vaqt yubora olmasin!
    if raw_scroll < 0 or raw_scroll > 100 or raw_video < 0 or raw_video > 100:
        return JsonResponse({'ok': False, 'error': "Foiz ko'rsatkichi 0 va 100 oralig'ida bo'lishi shart."}, status=400)
    if raw_seconds < 0:
        return JsonResponse({'ok': False, 'error': "Vaqt manfiy bo'lishi mumkin emas."}, status=400)

    # Bir heartbeat oralig'ida maksimal 30 soniya qo'shishga ruxsat (vaqtni sun'iy oshirib yuborishga qarshi)
    safe_seconds_delta = min(raw_seconds, 30)
    threshold = getattr(settings, 'MATERIAL_COMPLETION_THRESHOLD', 90)

    if is_admin_or_preview:
        return JsonResponse({
            'ok': True,
            'is_teacher_preview': True,
            'max_scroll_percent': raw_scroll,
            'video_watch_percent': raw_video,
            'is_completed': (raw_scroll >= threshold or raw_video >= threshold),
        })

    now = timezone.now()
    today = now.date()

    if item_type == 'chapter':
        chapter = get_object_or_404(Chapter, id=int(item_id), status=ContentStatus.PUBLISHED,
                                    book__status=ContentStatus.PUBLISHED)
        prog, _ = UserChapterProgress.objects.get_or_create(user=user, chapter=chapter)

        # Rate-limit: oxirgi yangilanishdan o'tgan haqiqiy soniyadan ko'p qo'shilmasin
        if prog.last_read_at and safe_seconds_delta > 0:
            elapsed = max(1, int((now - prog.last_read_at).total_seconds()) + 2)
            safe_seconds_delta = min(safe_seconds_delta, elapsed, 30)

        old_mins = prog.reading_seconds // 60
        prog.reading_seconds += safe_seconds_delta
        new_mins = prog.reading_seconds // 60
        mins_delta = max(0, new_mins - old_mins)

        if raw_scroll > prog.max_scroll_percent:
            prog.max_scroll_percent = raw_scroll
        just_completed = False
        # Bobni "o'qildi" deb hisoblash uchun faqat oxirigacha skroll yetarli emas:
        # kutilgan o'qish vaqtining kamida ~30% i (15 soniya .. 3 daqiqa) sarflangan bo'lishi kerak.
        min_seconds = min_reading_seconds(chapter.word_count or len((chapter.content or '').split()))
        if prog.max_scroll_percent >= threshold and prog.reading_seconds >= min_seconds and not prog.is_completed:
            prog.is_completed = True
            prog.completed_at = now
            just_completed = True
        elif prog.is_completed and not prog.completed_at:
            prog.completed_at = now
        prog.save()

        if mins_delta > 0 or just_completed:
            daily, _ = DailyActivity.objects.get_or_create(user=user, date=today)
            update_kwargs = {}
            if mins_delta > 0:
                update_kwargs['minutes_spent'] = F('minutes_spent') + mins_delta
            if just_completed:
                update_kwargs['chapters_read'] = F('chapters_read') + 1
            if update_kwargs:
                DailyActivity.objects.filter(id=daily.id).update(**update_kwargs)
            if mins_delta > 0:
                User.objects.filter(id=user.id).update(total_study_minutes=F('total_study_minutes') + mins_delta)

        if just_completed:
            refresh_badges(user, only={'first_step', 'ten_chapters', 'whole_book', 'ten_hours'})
        elif mins_delta > 0:
            refresh_badges(user, only={'ten_hours'})

        return JsonResponse({
            'ok': True,
            'active_seconds': prog.reading_seconds,
            'max_scroll_percent': prog.max_scroll_percent,
            'is_completed': prog.is_completed,
            'min_seconds': min_seconds,
        })

    else:
        material = get_object_or_404(Material, id=int(item_id), status=ContentStatus.PUBLISHED,
                                     book__status=ContentStatus.PUBLISHED)
        prog, created = UserMaterialProgress.objects.get_or_create(user=user, material=material)

        if not created and prog.last_read_at and safe_seconds_delta > 0:
            elapsed = max(1, int((now - prog.last_read_at).total_seconds()) + 2)
            safe_seconds_delta = min(safe_seconds_delta, elapsed, 30)

        old_mins = prog.active_seconds // 60
        prog.active_seconds += safe_seconds_delta
        new_mins = prog.active_seconds // 60
        mins_delta = max(0, new_mins - old_mins)

        if raw_scroll > prog.max_scroll_percent:
            prog.max_scroll_percent = raw_scroll
        if raw_video > prog.video_watch_percent:
            prog.video_watch_percent = raw_video

        if material.material_type == MaterialType.VIDEO:
            effective_pct = prog.video_watch_percent if material.file else max(prog.max_scroll_percent, prog.video_watch_percent)
        else:
            effective_pct = prog.max_scroll_percent
        if material.material_type in (MaterialType.TEXT, MaterialType.HTML):
            material_min_seconds = min_reading_seconds(len((material.text_content or '').split()))
        elif material.material_type in (MaterialType.PDF, MaterialType.DOCX, MaterialType.PPTX):
            material_min_seconds = 30
        else:
            material_min_seconds = 0
        if effective_pct >= threshold and prog.active_seconds >= material_min_seconds and not prog.is_completed:
            prog.is_completed = True
            prog.completed_at = now
        prog.save()

        if mins_delta > 0:
            daily, _ = DailyActivity.objects.get_or_create(user=user, date=today)
            DailyActivity.objects.filter(id=daily.id).update(minutes_spent=F('minutes_spent') + mins_delta)
            User.objects.filter(id=user.id).update(total_study_minutes=F('total_study_minutes') + mins_delta)

        return JsonResponse({
            'ok': True,
            'active_seconds': prog.active_seconds,
            'max_scroll_percent': prog.max_scroll_percent,
            'video_watch_percent': prog.video_watch_percent,
            'is_completed': prog.is_completed,
        })


def compute_path_progress(user, path):
    """Bitta o'quv yo'li bo'yicha talabaning holati: har bir qadam (tugagan/joriy/qulflangan), foiz va davom ettirish havolasi."""
    steps = list(path.steps.all().order_by('order', 'id'))
    # Agar yangi LearningPathStep bo'sh bo'lsa, eski LearningPathItem larni ham qo'llab-quvvatlash
    if not steps and path.items.exists():
        for item in path.items.all():
            steps.append(LearningPathStep(
                path=path,
                title=item.book.title,
                step_type=LearningPathStep.StepType.BOOK,
                book=item.book,
                is_required=True,
                order=item.step_number
            ))

    total_steps = len(steps)
    completed_steps_count = 0
    all_req_materials_done = True

    # Avval barcha majburiy kitob/material qadamlari bajarilganini tekshiramiz
    for st in steps:
        if st.is_required and st.step_type in (LearningPathStep.StepType.BOOK, LearningPathStep.StepType.MATERIAL):
            if not is_step_completed_by_user(user, st):
                all_req_materials_done = False

    steps_info = []
    prev_required_done = True
    continue_url = None

    for st in steps:
        is_done = is_step_completed_by_user(user, st)
        if is_done:
            completed_steps_count += 1

        # Qulflanish qoidasi:
        # 1) Lab va Vazifa qadamlari barcha majburiy materiallar tugamaguncha qulflangan
        # 2) Agar path.enforce_sequential=True bo'lsa, oldingi majburiy qadam tugamaguncha keyingi qadam qulflangan
        is_locked = False
        if not (user.is_authenticated and getattr(user, 'is_admin_user', False)):
            if st.step_type in (LearningPathStep.StepType.LAB, LearningPathStep.StepType.ASSIGNMENT):
                if not all_req_materials_done:
                    is_locked = True
            elif path.enforce_sequential and not prev_required_done:
                is_locked = True

        if st.is_required and not is_done:
            prev_required_done = False

        # Qadam havolasi va sarlavhasi
        step_url = "#"
        step_title = st.title
        step_badge = st.get_step_type_display()

        if st.step_type == LearningPathStep.StepType.BOOK and st.book:
            step_title = step_title or st.book.title
            first_ch = st.book.chapters.filter(status=ContentStatus.PUBLISHED).order_by('order', 'chapter_number').first()
            first_mat = st.book.materials.filter(status=ContentStatus.PUBLISHED).order_by('order', 'id').first()
            if first_ch:
                step_url = f"/oqish/{st.book.slug}/{first_ch.slug}/"
            elif first_mat:
                step_url = f"/material/{st.book.slug}/{first_mat.slug}/"
        elif st.step_type == LearningPathStep.StepType.MATERIAL and st.material:
            step_title = step_title or st.material.title
            step_badge = st.material.get_material_type_display()
            step_url = f"/material/{st.material.book.slug}/{st.material.slug}/"
        elif st.step_type == LearningPathStep.StepType.LAB and st.lab_task:
            step_title = step_title or st.lab_task.title
            step_url = f"/lab/{st.lab_task.slug}/"
        elif st.step_type == LearningPathStep.StepType.ASSIGNMENT and st.assignment:
            step_title = step_title or st.assignment.title
            step_url = f"/vazifa/{st.assignment.slug}/"

        status_key = 'completed' if is_done else ('locked' if is_locked else 'in_progress')
        status_label = "Tugatilgan" if is_done else ("Qulflangan" if is_locked else "Jarayonda")
        lock_reason = ""
        if is_locked:
            if st.step_type in (LearningPathStep.StepType.LAB, LearningPathStep.StepType.ASSIGNMENT):
                lock_reason = "Avval ushbu o'quv yo'lidagi barcha majburiy kitob va materiallarni tugating."
            else:
                lock_reason = "Avval oldingi majburiy bosqichni tugating."

        if not is_done and not is_locked and not continue_url and step_url != "#":
            continue_url = step_url

        steps_info.append({
            'step': st,
            'title': step_title,
            'badge': step_badge,
            'step_type_label': step_badge,
            'url': step_url,
            'status': status_key,
            'status_label': status_label,
            'lock_reason': lock_reason,
            'is_required': st.is_required,
            'type': st.step_type,
        })

    percent = int((completed_steps_count / total_steps) * 100) if total_steps > 0 else 0
    if not continue_url and steps_info:
        continue_url = steps_info[0]['url']

    return {
        'path': path,
        'steps': steps_info,
        'total_steps': total_steps,
        'total_count': total_steps,
        'completed_steps': completed_steps_count,
        'completed_count': completed_steps_count,
        'percent': percent,
        'continue_url': continue_url,
    }


def learning_paths_view(request):
    """O'quv yo'llari ro'yxati (kartalar). Har bir yo'lning batafsil xaritasi — path_detail_view."""
    user = request.user
    paths = LearningPath.objects.filter(
        is_active=True, status=ContentStatus.PUBLISHED
    ).select_related('language', 'section').prefetch_related(
        'items__book__chapters', 'steps__book__chapters', 'steps__book__materials',
        'steps__material__book', 'steps__lab_task', 'steps__assignment',
    ).order_by('order', 'id')
    paths_data = [compute_path_progress(user, path) for path in paths]
    return render(request, 'courses/paths.html', {'paths_data': paths_data, 'paths': paths})


def path_detail_view(request, slug):
    """Bitta o'quv yo'lining xaritasi: qadamlar ketma-ketligi, holati va keyingi qadam."""
    user = request.user
    qs = LearningPath.objects.all() if (user.is_authenticated and getattr(user, 'is_admin_user', False)) \
        else LearningPath.objects.filter(is_active=True, status=ContentStatus.PUBLISHED)
    path = get_object_or_404(qs.select_related('language', 'section'), slug=slug)
    data = compute_path_progress(user, path)
    next_step = next((st for st in data['steps'] if st['status'] == 'in_progress'), None)
    return render(request, 'courses/path_detail.html', {'pdata': data, 'path': path, 'next_step': next_step})


def search_view(request):
    """Kitoblar, boblar, materiallar, o'quv yo'llari, laboratoriya va vazifalar bo'yicha global qidiruv"""
    q = request.GET.get('q', '').strip()
    chapters = []
    books = []
    materials = []
    paths = []
    labs = []
    assignments = []

    if q:
        books = Book.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q) | Q(author__icontains=q) | Q(section__name__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('section', 'language').prefetch_related('chapters', 'materials')[:10]

        chapters = Chapter.objects.filter(
            Q(title__icontains=q) | Q(content__icontains=q) | Q(summary__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('book')[:15]

        materials = Material.objects.filter(
            Q(title__icontains=q) | Q(text_content__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('book')[:10]

        paths = LearningPath.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q),
            status=ContentStatus.PUBLISHED, is_active=True
        ).select_related('language', 'section')[:6]

        labs = LabTask.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q) | Q(language__name__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('language')[:12]

        assignments = Assignment.objects.filter(
            Q(title__icontains=q) | Q(description__icontains=q),
            status=ContentStatus.PUBLISHED
        ).select_related('language', 'section')[:10]

    popular_tags = ['Python', 'JavaScript', 'SQL', 'C++', 'Java', 'Go', 'Funksiya', 'Algoritm']

    context = {
        'q': q,
        'chapters': chapters,
        'books': books,
        'materials': materials,
        'paths': paths,
        'labs': labs,
        'assignments': assignments,
        'popular_tags': popular_tags,
    }
    return render(request, 'courses/search.html', context)


TIMER_GRACE_SECONDS = 30


def _is_admin_or_preview(request) -> bool:
    user = request.user
    return user.is_authenticated and (
        getattr(user, 'is_admin_user', False) or bool(request.session.get('teacher_preview_mode', False))
    )


def _assignment_state(user, assignment, *, is_preview: bool):
    """Talabaning shu topshiriq bo'yicha holati: urinishlar, taymer, o'tganmi."""
    state = {
        'attempts_used': 0, 'attempts_left': None, 'has_passed': False, 'best_score': None,
        'can_submit': True, 'block_reason': '', 'remaining_seconds': None,
    }
    if not user.is_authenticated:
        state['can_submit'] = False
        state['block_reason'] = "Topshirish uchun tizimga kiring."
        return state
    subs = AssignmentSubmission.objects.filter(user=user, assignment=assignment)
    state['attempts_used'] = subs.count()
    state['has_passed'] = subs.filter(is_passed=True).exists()
    state['best_score'] = subs.aggregate(m=Max('score'))['m']
    if is_preview:
        return state
    if not assignment.is_open:
        state['can_submit'] = False
        state['block_reason'] = "Bu topshiriq hozircha yopiq: o'qituvchi topshirishni to'xtatgan."
    elif assignment.max_attempts:
        left = max(0, assignment.max_attempts - state['attempts_used'])
        state['attempts_left'] = left
        if left == 0:
            state['can_submit'] = False
            state['block_reason'] = f"Barcha urinishlar ({assignment.max_attempts} ta) tugagan."
    return state


def _timer_remaining(user, assignment, *, create: bool):
    """Vaqt chegarali sinov uchun qolgan soniyalar (server vaqti bo'yicha)."""
    if not assignment.is_timed:
        return None
    start = AssignmentStart.objects.filter(user=user, assignment=assignment).first()
    if start is None:
        if not create:
            return None
        start = AssignmentStart.objects.create(user=user, assignment=assignment)
    elapsed = (timezone.now() - start.started_at).total_seconds()
    return int(assignment.duration_minutes * 60 - elapsed)


def homework_list_view(request):
    """
    Vazifalar va Sinovlar yagona bo'limi (/vazifa).
    Har bir topshiriqda uning turi ('Vazifa' yoki 'Sinov') hamda formati ('Kod' yoki 'Test') ko'rinadi.
    """
    user = request.user
    tur_filter = request.GET.get('tur', '').strip()
    format_filter = request.GET.get('format', '').strip()
    q = request.GET.get('q', '').strip()

    assignments = Assignment.objects.filter(status=ContentStatus.PUBLISHED).select_related(
        'course', 'section', 'language', 'book'
    ).annotate(q_total=Count('questions', distinct=True)).order_by('order', 'id')

    if tur_filter in AssignmentType.values:
        assignments = assignments.filter(assignment_type=tur_filter)
    if format_filter in SubmissionFormat.values:
        assignments = assignments.filter(submission_format=format_filter)
    if q:
        assignments = assignments.filter(Q(title__icontains=q) | Q(description__icontains=q))

    user_submissions = {}
    if user.is_authenticated:
        for s in AssignmentSubmission.objects.filter(user=user).order_by('submitted_at'):
            best = user_submissions.get(s.assignment_id)
            if best is None or s.score > best.score or (s.is_passed and not best.is_passed):
                user_submissions[s.assignment_id] = s

    all_published = Assignment.objects.filter(status=ContentStatus.PUBLISHED)
    locked_assignment_reasons = {}
    assignments = list(assignments)
    for asg in assignments:
        if asg.book_id or asg.learning_path_steps.exists():
            is_lck, lck_reason, _ = check_lab_or_assignment_lock(user, assignment=asg)
            if is_lck:
                locked_assignment_reasons[asg.id] = lck_reason

    context = {
        'assignments': assignments,
        'user_submissions': user_submissions,
        'locked_assignment_reasons': locked_assignment_reasons,
        'locked_assignment_ids': set(locked_assignment_reasons.keys()),
        'total_count': all_published.count(),
        'homework_count': all_published.filter(assignment_type=AssignmentType.HOMEWORK).count(),
        'assessment_count': all_published.filter(assignment_type=AssignmentType.ASSESSMENT).count(),
        'current_tur': tur_filter,
        'current_format': format_filter,
        'q': q,
    }
    return render(request, 'courses/homework.html', context)


def assessments_view(request):
    """Eski /sinov/ havolasi: faqat sinovlar ro'yxati."""
    request.GET = request.GET.copy()
    request.GET['tur'] = 'assessment'
    return homework_list_view(request)


def assessment_redirect_detail(request, slug):
    """Eski /sinov/<slug>/ manzilini yangi /vazifa/<slug>/ ga yo'naltirish"""
    return redirect('courses:assignment_detail', slug=slug)


@ensure_csrf_cookie
def assignment_detail_view(request, slug):
    user = request.user
    if user.is_authenticated and getattr(user, 'is_admin_user', False):
        assignment = get_object_or_404(Assignment.objects.select_related('language'), slug=slug)
    else:
        assignment = get_object_or_404(Assignment.objects.select_related('language'), slug=slug, status=ContentStatus.PUBLISHED)

    is_locked, lock_reason, blocking_book = check_lab_or_assignment_lock(user, assignment=assignment)
    if is_locked:
        return render(request, 'laboratory/lab_locked.html', {
            'assignment': assignment, 'lock_reason': lock_reason, 'blocking_book': blocking_book,
        }, status=403)

    is_preview = _is_admin_or_preview(request)
    state = _assignment_state(user, assignment, is_preview=is_preview)
    started = request.GET.get('boshlash') == '1' or request.method == 'POST'
    if user.is_authenticated and not is_preview and state['can_submit'] and assignment.is_timed:
        if started:
            state['remaining_seconds'] = _timer_remaining(user, assignment, create=True)
        else:
            state['remaining_seconds'] = _timer_remaining(user, assignment, create=False)
    timer_not_started = (assignment.is_timed and not is_preview and user.is_authenticated
                         and state['can_submit'] and state['remaining_seconds'] is None)

    last_submission = None
    if user.is_authenticated:
        last_submission = AssignmentSubmission.objects.filter(user=user, assignment=assignment).order_by('-submitted_at').first()

    # To'g'ri javoblar faqat o'tgandan yoki urinishlar tugagandan keyin ko'rsatiladi
    show_answers = bool(last_submission) and (state['has_passed'] or state['attempts_left'] == 0 or is_preview)

    questions = list(assignment.questions.all().order_by('order', 'id'))
    user_answers = {}
    if last_submission and last_submission.answers_json:
        try:
            user_answers = json.loads(last_submission.answers_json)
        except (ValueError, TypeError):
            user_answers = {}
    for q_obj in questions:
        info = user_answers.get(str(q_obj.id)) if isinstance(user_answers, dict) else None
        q_obj.user_choice = info.get('choice', '') if isinstance(info, dict) else ''
        q_obj.user_is_correct = (info.get('is_correct') if isinstance(info, dict) else None) if show_answers else None

    visible_tests = list(assignment.test_cases.filter(is_hidden=False).order_by('order', 'id'))
    context = {
        'assignment': assignment,
        'questions': questions,
        'last_submission': last_submission,
        'current_code': (last_submission.code if last_submission and last_submission.code else assignment.starter_code),
        'is_code': assignment.submission_format == SubmissionFormat.CODE,
        'is_quiz': assignment.submission_format == SubmissionFormat.QUIZ,
        'state': state,
        'show_answers': show_answers,
        'timer_not_started': timer_not_started,
        'visible_tests': visible_tests,
        'has_tests': assignment.test_cases.exists(),
        'is_preview': is_preview,
    }
    return render(request, 'courses/assignment_detail.html', context)


def _parse_request_payload(request):
    if request.content_type == 'application/json':
        try:
            body = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):
            return None, True
        return (body if isinstance(body, dict) else None), True
    return request.POST, False


@login_required
@require_POST
def assignment_submit_api(request, slug):
    """
    Vazifa yoki Sinovni topshirish / tekshirish API.
    POST /vazifa/<slug>/bajarish/
    """
    user = request.user
    if getattr(user, 'is_admin_user', False):
        assignment = get_object_or_404(Assignment, slug=slug)
    else:
        assignment = get_object_or_404(Assignment, slug=slug, status=ContentStatus.PUBLISHED)

    payload, is_json = _parse_request_payload(request)

    def fail(message, status=400):
        if is_json:
            return JsonResponse({'ok': False, 'error': message}, status=status)
        messages.error(request, message)
        return redirect('courses:assignment_detail', slug=slug)

    if payload is None:
        return fail("So'rov formati noto'g'ri.")

    is_locked, lock_reason, _ = check_lab_or_assignment_lock(user, assignment=assignment)
    if is_locked:
        return fail(lock_reason, 403)

    is_preview = _is_admin_or_preview(request)
    action = str(payload.get('action', 'submit'))
    is_run = action == 'run' and assignment.submission_format == SubmissionFormat.CODE

    if not throttle.hit('asg-submit', str(user.pk), getattr(settings, 'CODE_RUN_RATE_LIMIT', 20), 60):
        return fail("Juda ko'p so'rov yuborildi. Bir daqiqadan keyin qayta urinib ko'ring.", 429)

    state = _assignment_state(user, assignment, is_preview=is_preview)
    if not is_run and not state['can_submit']:
        return fail(state['block_reason'], 403)

    late = False
    if not is_run and not is_preview and assignment.is_timed:
        remaining = _timer_remaining(user, assignment, create=False)
        if remaining is None:
            return fail("Sinov boshlanmagan. Sahifani yangilab, «Sinovni boshlash» tugmasini bosing.", 403)
        if remaining < -TIMER_GRACE_SECONDS:
            late = True

    # ---------------- QUIZ ----------------
    if assignment.submission_format == SubmissionFormat.QUIZ:
        questions = list(assignment.questions.all())
        if not questions:
            return fail("Ushbu topshiriqda hali savollar mavjud emas.")
        if is_json:
            raw_answers = payload.get('answers', {})
            if not isinstance(raw_answers, dict):
                return fail("Javoblar formati noto'g'ri.")
        else:
            raw_answers = {k[2:]: v for k, v in payload.items() if k.startswith('q_')}

        answers, correct_count = {}, 0
        for q in questions:
            choice = str(raw_answers.get(str(q.id), '') or '').strip().upper()[:1]
            is_correct = choice == (q.correct_choice or '').upper()
            correct_count += int(is_correct)
            answers[str(q.id)] = {'choice': choice, 'is_correct': is_correct,
                                  'correct_choice': q.correct_choice, 'explanation': q.explanation}
        total_q = len(questions)
        score = 0 if late else int(round(correct_count * 100 / total_q))
        is_passed = score >= assignment.pass_percent
        feedback_msg = f"{total_q} ta savoldan {correct_count} tasiga to'g'ri javob berildi ({score}%)."
        if late:
            feedback_msg = "Vaqt tugaganidan keyin topshirildi — natija hisoblanmadi (0%)."
        code_value = ''
        exec_result = None
    # ---------------- CODE ----------------
    else:
        code = payload.get('code', '')
        custom_stdin = payload.get('custom_stdin', '')
        if not isinstance(code, str) or not isinstance(custom_stdin, str):
            return fail("Kod matn ko'rinishida yuborilishi kerak.")
        if not code.strip():
            return fail("Javob (kod) bo'sh bo'lishi mumkin emas.")
        tests = [TestSpec(tc.stdin, tc.expected_output, tc.is_hidden)
                 for tc in assignment.test_cases.all().order_by('order', 'id')]
        lang = assignment.language.code if assignment.language else 'python'
        grading_kwargs = dict(function_name=(assignment.required_function_name or '').strip(),
                              forbidden=(assignment.forbidden_constructs or '').strip(),
                              reference=assignment.reference_solution or '')
        if is_run:
            exec_result = grade_against_tests(lang, code, tests, is_submit=False, custom_stdin=custom_stdin, **grading_kwargs)
            return JsonResponse({'ok': True, 'action': 'run', **exec_result})

        code_value = code
        answers = None
        if tests:
            exec_result = grade_against_tests(lang, code, tests, is_submit=True, **grading_kwargs)
            if exec_result['status'] == 'runtime_unavailable':
                return fail(exec_result['error_message'] + " Urinish hisobga olinmadi.", 503)
            passed_n, total_n = exec_result['passed_count'], exec_result['total_count'] or 1
            score = 0 if late else int(round(passed_n * 100 / total_n))
            is_passed = exec_result['is_passed'] and not late and score >= assignment.pass_percent
            if late:
                feedback_msg = "Vaqt tugaganidan keyin topshirildi — natija hisoblanmadi (0%)."
            elif exec_result['is_passed']:
                feedback_msg = f"Barcha testlardan o'tdi ({passed_n}/{total_n})."
            else:
                feedback_msg = f"Testlardan {passed_n}/{total_n} tasi o'tdi. " + (exec_result.get('error_message') or '')
        else:
            exec_result = None
            score, is_passed = 0, False
            feedback_msg = "Javobingiz qabul qilindi. O'qituvchi tekshirib baho qo'yadi."

    xp_awarded = 0
    if not is_preview:
        already_passed = state['has_passed']
        AssignmentSubmission.objects.create(
            assignment=assignment, user=user, code=code_value,
            answers_json=json.dumps(answers, ensure_ascii=False) if answers else '',
            score=score, max_score=100, is_passed=is_passed, feedback=feedback_msg.strip(),
        )
        AssignmentStart.objects.filter(user=user, assignment=assignment).delete()
        if is_passed and not already_passed and award_xp(user, assignment.xp_reward, 'assignment', object_id=assignment.id):
            xp_awarded = assignment.xp_reward
        refresh_badges(user, only={'homework_1', 'top_student'})
    else:
        feedback_msg += " [O'qituvchi sinov rejimi: natija saqlanmadi]"

    new_state = _assignment_state(user, assignment, is_preview=is_preview)
    reveal = is_passed or new_state['attempts_left'] == 0 or is_preview
    if is_json:
        data = {
            'ok': True, 'action': 'submit', 'is_teacher_preview': is_preview,
            'score': score, 'is_passed': is_passed, 'feedback': feedback_msg, 'xp_awarded': xp_awarded,
            'attempts_left': new_state['attempts_left'],
        }
        if assignment.submission_format == SubmissionFormat.QUIZ:
            data.update({'correct_count': correct_count, 'total_count': total_q})
            if reveal:
                data['answers'] = answers
        elif exec_result:
            data.update({k: exec_result.get(k) for k in ('status', 'passed_count', 'total_count', 'details',
                                                         'stdout', 'stderr', 'compiler_output', 'error_message')})
        return JsonResponse(data)

    level = messages.success if is_passed else messages.warning
    level(request, f"Natija: {score}% — {feedback_msg}" + (f" +{xp_awarded} XP" if xp_awarded else ""))
    return redirect('courses:assignment_detail', slug=slug)


@login_required
@require_POST
def chapter_feedback_api(request, chapter_id):
    feedback = request.POST.get('feedback', '')
    if feedback not in ('positive', 'negative'):
        return JsonResponse({'ok': False, 'error': "Noto'g'ri qiymat."}, status=400)
    text = request.POST.get('feedback_text', '').strip()[:2000]
    chapter = get_object_or_404(Chapter, id=chapter_id, status=ContentStatus.PUBLISHED)
    prog, _ = UserChapterProgress.objects.get_or_create(user=request.user, chapter=chapter)
    prog.feedback = feedback
    prog.feedback_text = text
    prog.save(update_fields=['feedback', 'feedback_text'])
    return JsonResponse({'ok': True})


# -------------------------------------------------------------
# MASHQLAR: bobdagi «Talaba ishi» topshiriqlariga yozma javoblar
# -------------------------------------------------------------
@login_required
def exercises_view(request):
    books = Book.objects.filter(status=ContentStatus.PUBLISHED).prefetch_related(
        Prefetch('chapters', queryset=Chapter.objects.filter(status=ContentStatus.PUBLISHED).exclude(student_work='')
                 .order_by('order', 'chapter_number'), to_attr='exercise_chapters')
    ).order_by('order', 'title')
    answers = {a.chapter_id: a for a in ChapterExerciseAnswer.objects.filter(user=request.user)}
    data = []
    for b in books:
        if not b.exercise_chapters:
            continue
        items = [{'chapter': ch, 'answer': answers.get(ch.id)} for ch in b.exercise_chapters]
        data.append({'book': b, 'items': items, 'done': sum(1 for i in items if i['answer']), 'total': len(items)})
    return render(request, 'courses/exercises.html', {'books_data': data, 'answered_total': len(answers)})


@login_required
def exercise_detail_view(request, book_slug, chapter_slug):
    book = get_object_or_404(Book, slug=book_slug, status=ContentStatus.PUBLISHED)
    chapter = get_object_or_404(Chapter, book=book, slug=chapter_slug, status=ContentStatus.PUBLISHED)
    if not (chapter.student_work or '').strip():
        messages.info(request, "Bu bobda mashq topshirig'i yo'q.")
        return redirect('courses:exercises')
    answer = ChapterExerciseAnswer.objects.filter(user=request.user, chapter=chapter).first()
    if request.method == 'POST':
        text = request.POST.get('answer_text', '').strip()
        if not text:
            messages.error(request, "Javob bo'sh bo'lishi mumkin emas.")
        elif len(text) > 20000:
            messages.error(request, "Javob juda uzun (maksimal 20 000 belgi).")
        else:
            if answer is None:
                answer = ChapterExerciseAnswer(user=request.user, chapter=chapter)
            if answer.answer_text != text:
                answer.status = ChapterExerciseAnswer.Status.SUBMITTED
            answer.answer_text = text
            answer.save()
            refresh_badges(request.user, only={'ten_exercises'})
            messages.success(request, "Javobingiz saqlandi. O'qituvchi o'qib chiqib izoh qoldiradi.")
            return redirect('courses:exercise_detail', book_slug=book.slug, chapter_slug=chapter.slug)
    return render(request, 'courses/exercise_detail.html', {'book': book, 'chapter': chapter, 'answer': answer})
