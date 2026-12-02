import os
import re
from pathlib import Path
from typing import Tuple, Optional, List, Dict, Any
from django.conf import settings
from django.utils.html import escape
from .models import Book, Chapter, Material, UserChapterProgress, UserMaterialProgress, LearningPathStep, ContentStatus


def sanitize_uploaded_filename(filename: str) -> str:
    """Fayl nomidagi xavfli belgilarni tozalaydi."""
    p = Path(filename)
    ext = p.suffix.lower()
    stem = re.sub(r'[^a-zA-Z0-9_\-]', '_', p.stem)[:80] or 'material_file'
    return f"{stem}{ext}"


def validate_material_upload(uploaded_file, material_type: str) -> Optional[str]:
    """
    Yuklanayotgan faylning kengaytmasi va hajmini tekshiradi.
    Xato bo'lsa o'zbekcha xabar qaytaradi, to'g'ri bo'lsa None.
    """
    if not uploaded_file:
        return None
    ext = Path(uploaded_file.name).suffix.lower()
    allowed_map = getattr(settings, 'ALLOWED_MATERIAL_EXTENSIONS', {})
    allowed_exts = allowed_map.get(material_type, set())

    # Har qanday holatda bajariladigan/skript fayllarni qat'iy taqiqlash
    forbidden_exts = {'.exe', '.bat', '.cmd', '.sh', '.ps1', '.php', '.jsp', '.asp', '.aspx', '.dll', '.msi', '.vbs'}
    if ext in forbidden_exts:
        return f"Xavfsizlik qoidasi: «{ext}» turidagi bajariluvchi fayllarni yuklash qat'iyan taqiqlangan."

    if allowed_exts and ext not in allowed_exts:
        allowed_str = ", ".join(sorted(allowed_exts))
        return f"Tanlangan material turi uchun «{ext}» formati mos emas. Ruxsat etilgan formatlar: {allowed_str}"

    max_mb = getattr(settings, 'MAX_MATERIAL_FILE_SIZE_MB', 50)
    max_bytes = max_mb * 1024 * 1024
    if uploaded_file.size > max_bytes:
        return f"Fayl hajmi juda katta ({uploaded_file.size // (1024 * 1024)} MB). Maksimal ruxsat etilgan hajm: {max_mb} MB."

    uploaded_file.name = sanitize_uploaded_filename(uploaded_file.name)
    return None


def get_video_embed_url(raw_url: str) -> Optional[str]:
    """YouTube yoki Vimeo havolasini iframe embed formatiga o'giradi."""
    if not raw_url:
        return None
    url = raw_url.strip()
    yt_match = re.search(r'(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/)([a-zA-Z0-9_\-]{6,20})', url)
    if yt_match:
        return f"https://www.youtube.com/embed/{yt_match.group(1)}"
    vimeo_match = re.search(r'vimeo\.com/(?:video/)?(\d+)', url)
    if vimeo_match:
        return f"https://player.vimeo.com/video/{vimeo_match.group(1)}"
    return None


def convert_docx_to_html(file_path: str) -> Tuple[Optional[str], Optional[str]]:
    """
    .docx faylni python-docx yordamida xavfsiz HTML ko'rinishiga o'giradi.
    Qaytaradi: (html_content, error_message)
    """
    if not os.path.exists(file_path):
        return None, "Fayl topilmadi."
    if not file_path.lower().endswith('.docx'):
        return None, "Eski .doc formatini brauzerda ko'rsatib bo'lmaydi. Pastdagi tugma orqali yuklab oling."
    try:
        import docx
        doc = docx.Document(file_path)
        parts = []
        for para in doc.paragraphs:
            txt = para.text.strip()
            if not txt:
                continue
            style_name = (para.style.name or '').lower() if para.style else ''
            safe_txt = escape(txt)
            if 'heading 1' in style_name or 'title' in style_name:
                parts.append(f"<h3>{safe_txt}</h3>")
            elif 'heading 2' in style_name:
                parts.append(f"<h4>{safe_txt}</h4>")
            elif 'heading' in style_name:
                parts.append(f"<h5>{safe_txt}</h5>")
            elif 'list' in style_name:
                parts.append(f"<ul><li>{safe_txt}</li></ul>")
            else:
                parts.append(f"<p>{safe_txt}</p>")

        for table in doc.tables:
            t_html = ['<div class="table-responsive-custom my-3"><table class="table-custom table-compact small"><tbody>']
            for row in table.rows:
                t_html.append('<tr>')
                for cell in row.cells:
                    t_html.append(f"<td>{escape(cell.text.strip())}</td>")
                t_html.append('</tr>')
            t_html.append('</tbody></table></div>')
            parts.append("".join(t_html))

        if not parts:
            return "<p class='text-muted'>Hujjat ichida matn topilmadi.</p>", None
        return "\n".join(parts), None
    except Exception as e:
        return None, f"Word hujjatni o'qishda xatolik: {str(e)}"


def convert_pptx_to_slides(file_path: str, cache_dir: Optional[str] = None,
                           cache_url: str = "") -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """
    .pptx taqdimotni slaydlar ro'yxatiga o'giradi: sarlavha, matnlar, jadvallar va slayddagi rasmlar.
    Rasmlar `cache_dir` ga bir marta yoziladi va `cache_url` orqali ko'rsatiladi.
    Qaytaradi: (slides_list, error_message)
    """
    if not os.path.exists(file_path):
        return None, "Fayl topilmadi."
    if not file_path.lower().endswith('.pptx'):
        return None, "Eski .ppt formatini brauzerda ko'rsatib bo'lmaydi. Pastdagi tugma orqali yuklab oling."
    try:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        prs = Presentation(file_path)
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
        slides_data = []

        def walk(shapes):
            for shp in shapes:
                if shp.shape_type == MSO_SHAPE_TYPE.GROUP:
                    yield from walk(shp.shapes)
                else:
                    yield shp

        for idx, slide in enumerate(prs.slides, start=1):
            title_shape = slide.shapes.title
            title_text = title_shape.text.strip() if (title_shape is not None and title_shape.has_text_frame and title_shape.text.strip()) else ""
            items, images, tables = [], [], []
            pic_n = 0
            for shape in walk(slide.shapes):
                if title_shape is not None and shape.shape_id == title_shape.shape_id:
                    continue
                if getattr(shape, 'has_text_frame', False) and shape.has_text_frame:
                    for p in shape.text_frame.paragraphs:
                        t = ''.join(r.text for r in p.runs).strip() or p.text.strip()
                        if t:
                            items.append({'text': t, 'level': min(int(p.level or 0), 3)})
                elif getattr(shape, 'has_table', False) and shape.has_table:
                    tables.append([[c.text.strip() for c in r.cells] for r in shape.table.rows])
                elif cache_dir and shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    try:
                        img = shape.image
                        ext = (img.ext or 'png').lower()
                        if ext not in ('png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'):
                            continue
                        pic_n += 1
                        name = f"s{idx}_{pic_n}.{ext}"
                        dest = os.path.join(cache_dir, name)
                        if not os.path.exists(dest):
                            with open(dest, 'wb') as fh:
                                fh.write(img.blob)
                        images.append(f"{cache_url.rstrip('/')}/{name}")
                    except Exception:
                        continue
            notes = ""
            try:
                if slide.has_notes_slide:
                    notes = (slide.notes_slide.notes_text_frame.text or "").strip()
            except Exception:
                notes = ""
            slides_data.append({
                'number': idx, 'title': title_text or f"{idx}-slayd", 'has_title': bool(title_text),
                'items': items, 'images': images, 'tables': tables, 'notes': notes,
            })
        return slides_data, None
    except Exception as e:
        return None, f"PowerPoint taqdimotini o'qishda xatolik: {str(e)}"


# -------------------------------------------------------------
# Fayl turini avtomatik aniqlash (kengaytma + fayl ichidagi "imzo")
# -------------------------------------------------------------
EXTENSION_TYPE_MAP = {
    '.pdf': 'pdf',
    '.docx': 'docx', '.doc': 'docx',
    '.pptx': 'pptx', '.ppt': 'pptx',
    '.html': 'html', '.htm': 'html',
    '.mp4': 'video', '.webm': 'video', '.ogg': 'video', '.ogv': 'video', '.mov': 'video', '.m4v': 'video',
    '.md': 'text', '.markdown': 'text', '.txt': 'text',
}
OTHER_ALLOWED_EXTENSIONS = {
    '.zip', '.rar', '.7z', '.xlsx', '.xls', '.csv', '.json', '.epub', '.odt', '.odp', '.ods', '.rtf',
    '.py', '.sql', '.cpp', '.c', '.h', '.java', '.go', '.js', '.ipynb',
    '.png', '.jpg', '.jpeg', '.gif', '.webp',
}
FORBIDDEN_EXTENSIONS = {'.exe', '.bat', '.cmd', '.sh', '.ps1', '.php', '.jsp', '.asp', '.aspx', '.dll',
                        '.msi', '.vbs', '.scr', '.com', '.jar', '.apk', '.svg', '.svgz', '.hta', '.lnk'}
TYPE_LABELS = {'pdf': 'PDF', 'docx': 'Word', 'pptx': 'PowerPoint (slaydlar)', 'html': 'HTML sahifa',
               'video': 'Video', 'text': 'Matn / Markdown', 'other': "Yuklab olinadigan fayl"}


def _sniff_type(head: bytes, uploaded_file) -> Optional[str]:
    """Fayl boshidagi baytlar bo'yicha haqiqiy turini aniqlaydi (kengaytmaga ishonmasdan)."""
    import zipfile
    if head.startswith(b'%PDF'):
        return 'pdf'
    if head.startswith(b'PK\x03\x04'):
        try:
            uploaded_file.seek(0)
            with zipfile.ZipFile(uploaded_file) as z:
                names = set(z.namelist())
            if 'ppt/presentation.xml' in names:
                return 'pptx'
            if 'word/document.xml' in names:
                return 'docx'
            return 'zip'
        except zipfile.BadZipFile:
            return None
        finally:
            uploaded_file.seek(0)
    if head.startswith(b'\xd0\xcf\x11\xe0'):
        return 'ole'           # eski .doc / .ppt / .xls
    if len(head) > 12 and head[4:8] == b'ftyp':
        return 'video'
    if head.startswith(b'\x1a\x45\xdf\xa3') or head.startswith(b'OggS'):
        return 'video'
    if head.startswith(b'MZ') or head.startswith(b'\x7fELF'):
        return 'exe'
    try:
        txt = head.decode('utf-8')
    except UnicodeDecodeError:
        try:
            txt = head[:-3].decode('utf-8')   # ko'p baytli belgi o'rtasidan kesilgan bo'lishi mumkin
        except UnicodeDecodeError:
            return None
    low = txt.lstrip('﻿ \r\n\t').lower()
    if low.startswith('<!doctype html') or low.startswith('<html') or '<body' in low[:2000]:
        return 'html'
    return 'textual'


def detect_material_type(uploaded_file) -> Tuple[Optional[str], Optional[str]]:
    """
    Yuklangan faylning turini avtomatik aniqlaydi va tekshiradi.
    Qaytaradi: (material_type, xato_xabari). Admin hech narsa tanlashi shart emas.
    """
    if not uploaded_file:
        return None, "Fayl tanlanmagan."
    ext = Path(uploaded_file.name).suffix.lower()
    if ext in FORBIDDEN_EXTENSIONS:
        return None, f"«{uploaded_file.name}»: {ext} turidagi fayllarni xavfsizlik sababli yuklab bo'lmaydi."
    max_mb = getattr(settings, 'MAX_MATERIAL_FILE_SIZE_MB', 50)
    if uploaded_file.size > max_mb * 1024 * 1024:
        return None, f"«{uploaded_file.name}» juda katta ({uploaded_file.size // (1024 * 1024)} MB). Maksimal: {max_mb} MB."
    if uploaded_file.size == 0:
        return None, f"«{uploaded_file.name}» bo'sh fayl."

    uploaded_file.seek(0)
    head = uploaded_file.read(4096)
    uploaded_file.seek(0)
    sniffed = _sniff_type(head, uploaded_file)
    if sniffed == 'exe':
        return None, f"«{uploaded_file.name}» bajariladigan dastur fayli — yuklab bo'lmaydi."

    by_ext = EXTENSION_TYPE_MAP.get(ext)
    if sniffed in ('pdf', 'pptx', 'docx', 'html', 'video'):
        if by_ext and by_ext != sniffed and not (by_ext == 'text' and sniffed == 'html'):
            # Kengaytma noto'g'ri qo'yilgan — fayl ichidagi haqiqiy turiga ishonamiz
            pass
        return sniffed, None
    if sniffed == 'ole':
        return (by_ext if by_ext in ('docx', 'pptx') else 'other'), None
    if by_ext in ('pdf', 'pptx', 'docx', 'video'):
        return None, (f"«{uploaded_file.name}» nomi {ext} bilan tugaydi, lekin ichi bu turga mos emas "
                      f"(fayl buzilgan yoki noto'g'ri saqlangan).")
    if by_ext == 'text' and sniffed == 'textual':
        return 'text', None
    if by_ext == 'html' and sniffed == 'textual':
        return 'html', None
    if ext in OTHER_ALLOWED_EXTENSIONS or sniffed == 'zip':
        return 'other', None
    if sniffed == 'textual' and ext in ('', '.text'):
        return 'text', None
    return None, f"«{uploaded_file.name}»: {ext or 'kengaytmasiz'} formatini qo'llab-quvvatlamaymiz."


def title_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r'[_\-\.]+', ' ', stem).strip()
    stem = re.sub(r'\s+', ' ', stem)
    return (stem[:1].upper() + stem[1:])[:200] if stem else "Material"


def create_material_from_upload(book: Book, uploaded_file, *, title: str = "", status: str = ContentStatus.PUBLISHED,
                                order: Optional[int] = None, forced_type: str = "") -> Tuple[Optional[Material], Optional[str]]:
    """Faylni tekshiradi, turini aniqlaydi va kitobga Material sifatida qo'shadi."""
    from django.utils.text import slugify
    mtype, err = detect_material_type(uploaded_file)
    if err:
        return None, err
    if forced_type and forced_type != 'auto':
        mtype = forced_type
    original_name = uploaded_file.name
    title = (title or title_from_filename(original_name)).strip()[:255]
    text_content = ""
    if mtype == 'text':
        uploaded_file.seek(0)
        raw = uploaded_file.read(2 * 1024 * 1024)
        uploaded_file.seek(0)
        text_content = raw.decode('utf-8', errors='replace')
        if Path(original_name).suffix.lower() == '.txt':
            # Oddiy matnni Markdown buzib yubormasligi uchun kod bloki sifatida emas, xatboshilar bilan saqlaymiz
            text_content = text_content.replace('\r\n', '\n')
    uploaded_file.name = sanitize_uploaded_filename(original_name)

    base = slugify(title, allow_unicode=False)[:60] or 'material'
    slug, n = base, 2
    while Material.objects.filter(book=book, slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    if order is None:
        order = (book.materials.count() or 0) + 1
    mat = Material.objects.create(book=book, title=title, slug=slug, material_type=mtype, file=uploaded_file,
                                  text_content=text_content, order=order, status=status)
    return mat, None


def is_book_completed_by_user(user, book: Book) -> Tuple[bool, str]:
    """
    Kitobning barcha nashr qilingan boblari va materiallari talaba tomonidan
    tugatilganligini tekshiradi.
    Qaytaradi: (is_completed, reason_if_locked)
    """
    if not user or not user.is_authenticated:
        return False, f"Avval tizimga kiring va «{book.title}» kitobini oxirigacha o'qing."
    if getattr(user, 'is_admin_user', False):
        return True, ""

    published_chapters = list(book.chapters.filter(status=ContentStatus.PUBLISHED))
    published_materials = list(book.materials.filter(status=ContentStatus.PUBLISHED))

    if not published_chapters and not published_materials:
        return True, ""

    if published_chapters:
        done_ch_ids = set(
            UserChapterProgress.objects.filter(
                user=user, chapter__in=published_chapters, is_completed=True
            ).values_list('chapter_id', flat=True)
        )
        missing_ch = [ch for ch in published_chapters if ch.id not in done_ch_ids]
        if missing_ch:
            return False, (
                f"Avval «{book.title}» kitobini oxirigacha o'qing! "
                f"(Boblardan {len(done_ch_ids)}/{len(published_chapters)} tasi tugatilgan; "
                f"navbatdagisi: «{missing_ch[0].title}»)."
            )

    if published_materials:
        done_mat_ids = set(
            UserMaterialProgress.objects.filter(
                user=user, material__in=published_materials, is_completed=True
            ).values_list('material_id', flat=True)
        )
        missing_mat = [m for m in published_materials if m.id not in done_mat_ids]
        if missing_mat:
            return False, (
                f"Avval «{book.title}» kitobidagi barcha o'quv materiallarini oxirigacha o'qing! "
                f"(Materiallardan {len(done_mat_ids)}/{len(published_materials)} tasi tugatilgan; "
                f"navbatdagisi: «{missing_mat[0].title}»)."
            )

    return True, ""


def is_step_completed_by_user(user, step: LearningPathStep) -> bool:
    """O'quv yo'lining bitta qadami talaba tomonidan bajarilganligini tekshiradi."""
    if not user or not user.is_authenticated:
        return False
    if step.step_type == LearningPathStep.StepType.BOOK and step.book:
        ok, _ = is_book_completed_by_user(user, step.book)
        return ok
    elif step.step_type == LearningPathStep.StepType.MATERIAL and step.material:
        return UserMaterialProgress.objects.filter(user=user, material=step.material, is_completed=True).exists()
    elif step.step_type == LearningPathStep.StepType.LAB and step.lab_task:
        from apps.results.models import UserTaskProgress
        return UserTaskProgress.objects.filter(user=user, task=step.lab_task, is_solved=True).exists()
    elif step.step_type == LearningPathStep.StepType.ASSIGNMENT and step.assignment:
        from .models import AssignmentSubmission
        return AssignmentSubmission.objects.filter(user=user, assignment=step.assignment, is_passed=True).exists()
    return True


def check_lab_or_assignment_lock(user, lab_task=None, assignment=None) -> Tuple[bool, str, Optional[Book]]:
    """
    4-ish va 5-ish qoidasi:
    1) Agar laboratoriya yoki vazifa kitobga biriktirilgan bo'lsa (book != None yoki chapter.book != None),
       shu kitobning barcha boblari va materiallari tugatilmaguncha qulflanadi.
    2) Agar laboratoriya yoki vazifa e'lon qilingan O'quv yo'lining (LearningPath) qadami bo'lsa,
       yo'ldagi barcha majburiy materiallar (kitob va materiallar) tugatilmaguncha qulflanadi.
    3) Admin/o'qituvchi uchun qulf ishlamaydi.
    Qaytaradi: (is_locked, lock_reason, blocking_book)
    """
    if user and user.is_authenticated and getattr(user, 'is_admin_user', False):
        return False, "", None

    # 1. Bevosita biriktirilgan kitobni tekshirish
    target_book = None
    if lab_task:
        target_book = lab_task.book
    elif assignment:
        target_book = assignment.book

    if target_book:
        ok, reason = is_book_completed_by_user(user, target_book)
        if not ok:
            return True, reason, target_book

    # 2. O'quv yo'li (LearningPath) qoidasini tekshirish
    step_filters = {'path__status': ContentStatus.PUBLISHED, 'path__is_active': True}
    if lab_task:
        path_steps = LearningPathStep.objects.filter(lab_task=lab_task, **step_filters).select_related('path')
    elif assignment:
        path_steps = LearningPathStep.objects.filter(assignment=assignment, **step_filters).select_related('path')
    else:
        path_steps = []

    for pstep in path_steps:
        path = pstep.path
        # Yo'ldagi barcha majburiy o'quv materiallari (kitob va material qadamlari)
        req_material_steps = LearningPathStep.objects.filter(
            path=path,
            is_required=True,
            step_type__in=[LearningPathStep.StepType.BOOK, LearningPathStep.StepType.MATERIAL]
        ).select_related('book', 'material').order_by('order', 'id')

        for mstep in req_material_steps:
            if not is_step_completed_by_user(user, mstep):
                step_label = mstep.title or (mstep.book.title if mstep.book else (mstep.material.title if mstep.material else "Material"))
                return True, (
                    f"Ushbu topshiriq «{path.title}» o'quv yo'liga biriktirilgan. "
                    f"Uni ochish uchun avval o'quv yo'lidagi barcha majburiy materiallarni (jumladan: «{step_label}») oxirigacha o'qing!"
                ), mstep.book

    return False, "", None
