from django.db import models
from django.utils.text import slugify
from django.conf import settings

class ContentStatus(models.TextChoices):
    DRAFT = 'draft', 'Qoralama'
    PUBLISHED = 'published', 'Nashr qilingan'
    ARCHIVED = 'archived', 'Arxivlangan'


class Section(models.Model):
    """
    Universitet yo'nalishlari/bo'limlari (masalan: Python, Java, C++, SQL, Ma'lumotlar tuzilmasi).
    Admin kodga tegilmasdan yangi bo'lim (masalan Java) qo'shishi mumkin.
    Ijro muhitidan butunlay ajratilgan (decoupled).
    """
    name = models.CharField(max_length=100, unique=True, verbose_name="Bo'lim nomi")
    slug = models.SlugField(max_length=100, unique=True, verbose_name="Slug")
    description = models.TextField(blank=True, verbose_name="Tavsif")
    icon = models.CharField(max_length=50, default="bi-folder2-open", verbose_name="Belgi (Bootstrap icon)")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartib raqami")
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")
    
    # Dasturlash tili bilan ixtiyoriy bog'liqlik (ijro muhitidan alohida)
    execution_language_hint = models.CharField(
        max_length=50, 
        blank=True, 
        null=True,
        help_text="Laboratoriya ijro muhiti identifikatori (python, cpp, sql yoki bo'sh)",
        verbose_name="Ijro tili identifikatori"
    )

    class Meta:
        verbose_name = "Bo'lim (Kategoriya)"
        verbose_name_plural = "Bo'limlar (Kategoriyalar)"
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Course(models.Model):
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='courses', verbose_name="Bo'lim")
    title = models.CharField(max_length=200, verbose_name="Kurs nomi")
    slug = models.SlugField(max_length=200, unique=True, verbose_name="Slug")
    description = models.TextField(blank=True, verbose_name="Tavsif")
    price_info = models.CharField(max_length=100, default="Universitet kursi", verbose_name="Narx yoki maqom")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Yaratilgan vaqti")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="O'zgartirilgan vaqti")

    class Meta:
        verbose_name = "Kurs"
        verbose_name_plural = "Kurslar"
        ordering = ['order', 'title']

    def __str__(self):
        return self.title


class Book(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='books', verbose_name="Bo'lim")
    language = models.ForeignKey('laboratory.LabLanguage', on_delete=models.SET_NULL, null=True, blank=True, related_name='books', verbose_name="Dasturlash tili / Yo'nalish")
    course = models.ForeignKey(Course, on_delete=models.SET_NULL, null=True, blank=True, related_name='books', verbose_name="Kurs (ixtiyoriy)")
    title = models.CharField(max_length=200, verbose_name="Kitob nomi")
    slug = models.SlugField(max_length=200, unique=True, verbose_name="Slug")
    author = models.CharField(max_length=200, blank=True, default="", verbose_name="Muallif(lar)")
    license_name = models.CharField(max_length=150, blank=True, default="", verbose_name="Litsenziya (masalan: CC BY-SA 4.0)")
    source_url = models.URLField(max_length=500, blank=True, default="", verbose_name="Rasmiy manba havolasi")
    description = models.TextField(blank=True, verbose_name="Tavsif")
    is_public_free = models.BooleanField(default=True, verbose_name="Barcha uchun ochiq (mehmonga ham)")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")
    badge_label = models.CharField(max_length=50, blank=True, default="", verbose_name="Yorliq (masalan: Yangi, Asosiy)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Kitob"
        verbose_name_plural = "Kitoblar"
        ordering = ['order', 'title']

    def __str__(self):
        return f"{self.title} ({self.section.name})"

    @property
    def published_chapters_count(self):
        return self.chapters.filter(status=ContentStatus.PUBLISHED).count()

    @property
    def published_materials_count(self):
        return self.materials.filter(status=ContentStatus.PUBLISHED).count()


class MaterialType(models.TextChoices):
    PDF = 'pdf', 'PDF hujjat (.pdf)'
    DOCX = 'docx', 'Word hujjat (.docx)'
    PPTX = 'pptx', 'PowerPoint taqdimot (.pptx)'
    HTML = 'html', 'HTML interaktiv sahifa (.html)'
    VIDEO = 'video', 'Video dars (fayl yoki YouTube/Vimeo)'
    TEXT = 'text', 'Matn / Markdown'
    OTHER = 'other', 'Boshqa fayl (Yuklab olish: .zip, .xlsx, .txt va h.k.)'


class Material(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='materials', verbose_name="Kitob")
    title = models.CharField(max_length=255, verbose_name="Material sarlavhasi")
    slug = models.SlugField(max_length=255, verbose_name="Slug")
    material_type = models.CharField(max_length=20, choices=MaterialType.choices, default=MaterialType.PDF, verbose_name="Material turi")
    file = models.FileField(upload_to='materials/%Y/%m/', null=True, blank=True, verbose_name="Yuklangan fayl")
    external_url = models.URLField(max_length=500, blank=True, verbose_name="Tashqi video / resurs havolasi (YouTube/Vimeo)")
    text_content = models.TextField(blank=True, verbose_name="Matn yoki HTML mazmuni")
    order = models.PositiveIntegerField(default=1, verbose_name="Tartib raqami")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "O'quv materiali"
        verbose_name_plural = "O'quv materiallari"
        ordering = ['order', 'id']
        unique_together = ('book', 'slug')

    def __str__(self):
        return f"{self.book.title} — {self.title} ({self.get_material_type_display()})"

    @property
    def file_extension(self):
        if self.file and self.file.name:
            import os
            return os.path.splitext(self.file.name)[1].lower()
        return ""


class UserMaterialProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='material_progress')
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='user_progress')
    started_at = models.DateTimeField(auto_now_add=True, verbose_name="Boshlagan vaqti")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="Tugatgan vaqti")
    last_read_at = models.DateTimeField(auto_now=True, verbose_name="Oxirgi faollik vaqti")
    active_seconds = models.PositiveIntegerField(default=0, verbose_name="Faol o'qish vaqti (soniya)")
    max_scroll_percent = models.PositiveIntegerField(default=0, verbose_name="Eng chuqur skroll foizi (0-100%)")
    video_watch_percent = models.PositiveIntegerField(default=0, verbose_name="Video ko'rilgan foizi (0-100%)")
    is_completed = models.BooleanField(default=False, verbose_name="Tugatilganmi")

    class Meta:
        verbose_name = "Talaba material o'qish holati"
        verbose_name_plural = "Talaba material o'qish holatlari"
        unique_together = ('user', 'material')
        ordering = ['-last_read_at']

    def __str__(self):
        return f"{self.user} — {self.material.title} ({self.max_scroll_percent}%)"


class Chapter(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='chapters', verbose_name="Kitob")
    title = models.CharField(max_length=255, verbose_name="Bob nomi")
    slug = models.SlugField(max_length=255, verbose_name="Bob slug")
    chapter_number = models.PositiveIntegerField(default=1, verbose_name="Bob raqami")
    word_count = models.PositiveIntegerField(default=0, verbose_name="So'zlar soni")
    code_blocks_count = models.PositiveIntegerField(default=0, verbose_name="Kod bloklari soni")
    content = models.TextField(verbose_name="Bob matni (Markdown / HTML)")
    summary = models.TextField(blank=True, verbose_name="Xulosa jadvali")
    student_work = models.TextField(blank=True, verbose_name="Talaba ishi (amaliy vazifa)")
    is_free_preview = models.BooleanField(default=True, verbose_name="Ochiq preview (mehmon/bepul o'qiy oladi)")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")

    class Meta:
        verbose_name = "Bob"
        verbose_name_plural = "Boblar"
        ordering = ['order', 'chapter_number']
        unique_together = ('book', 'slug')

    def __str__(self):
        return f"{self.book.title} - {self.chapter_number}-bob: {self.title}"


class LearningPath(models.Model):
    title = models.CharField(max_length=200, verbose_name="O'quv yo'li nomi")
    slug = models.SlugField(max_length=200, unique=True, verbose_name="Slug")
    description = models.TextField(verbose_name="Tavsif")
    language = models.ForeignKey('laboratory.LabLanguage', on_delete=models.SET_NULL, null=True, blank=True, related_name='learning_paths', verbose_name="Dasturlash tili / Yo'nalish")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='learning_paths', verbose_name="Bo'lim")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.DRAFT, verbose_name="Holati")
    enforce_sequential = models.BooleanField(default=False, verbose_name="Materiallarni ketma-ket qulflab ochish rejimi (False = ixtiyoriy tartib)")
    icon = models.CharField(max_length=50, default="bi-compass", verbose_name="Belgi")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")
    is_active = models.BooleanField(default=True, verbose_name="Faol")

    class Meta:
        verbose_name = "O'quv yo'li"
        verbose_name_plural = "O'quv yo'llari"
        ordering = ['order', 'id']

    def __str__(self):
        return self.title


class LearningPathItem(models.Model):
    path = models.ForeignKey(LearningPath, on_delete=models.CASCADE, related_name='items')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='path_items')
    step_number = models.PositiveIntegerField(default=1, verbose_name="Qadam raqami")
    note = models.CharField(max_length=255, blank=True, verbose_name="Izoh")

    class Meta:
        ordering = ['step_number']
        unique_together = ('path', 'book')


class LearningPathStep(models.Model):
    class StepType(models.TextChoices):
        BOOK = 'book', 'Kitob'
        MATERIAL = 'material', 'O\'quv materiali (PDF/Video/PPTX/Word/HTML)'
        LAB = 'lab', 'Laboratoriya mashqi'
        ASSIGNMENT = 'assignment', 'Vazifa / Sinov'

    path = models.ForeignKey(LearningPath, on_delete=models.CASCADE, related_name='steps', verbose_name="O'quv yo'li")
    title = models.CharField(max_length=200, blank=True, verbose_name="Qadam nomi (ixtiyoriy)")
    step_type = models.CharField(max_length=20, choices=StepType.choices, default=StepType.BOOK, verbose_name="Qadam turi")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, null=True, blank=True, related_name='learning_path_steps', verbose_name="Kitob")
    material = models.ForeignKey(Material, on_delete=models.CASCADE, null=True, blank=True, related_name='learning_path_steps', verbose_name="Material")
    lab_task = models.ForeignKey('laboratory.LabTask', on_delete=models.CASCADE, null=True, blank=True, related_name='learning_path_steps', verbose_name="Laboratoriya mashqi")
    assignment = models.ForeignKey('Assignment', on_delete=models.CASCADE, null=True, blank=True, related_name='learning_path_steps', verbose_name="Vazifa / Sinov")
    is_required = models.BooleanField(default=True, verbose_name="Majburiymi")
    order = models.PositiveIntegerField(default=1, verbose_name="Tartib raqami")

    class Meta:
        verbose_name = "O'quv yo'li qadami"
        verbose_name_plural = "O'quv yo'li qadamlari"
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.path.title} — #{self.order} ({self.get_step_type_display()})"


class UserChapterProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='chapter_progress')
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='user_progress')
    started_at = models.DateTimeField(auto_now_add=True, null=True, blank=True, verbose_name="Boshlagan vaqti")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="Tugatgan vaqti")
    is_completed = models.BooleanField(default=False, verbose_name="Tugallanganmi")
    reading_seconds = models.PositiveIntegerField(default=0, verbose_name="O'qilgan soniya")
    max_scroll_percent = models.PositiveIntegerField(default=0, verbose_name="Eng chuqur skroll foizi (0-100%)")
    last_read_at = models.DateTimeField(auto_now=True, verbose_name="Oxirgi o'qilgan vaqt")
    feedback = models.CharField(max_length=20, blank=True, null=True, verbose_name="Fikr (ha/yo'q)")
    feedback_text = models.TextField(blank=True, verbose_name="Talaba taklifi")

    class Meta:
        verbose_name = "Talaba bob o'qish holati"
        verbose_name_plural = "Talaba bob o'qish holatlari"
        unique_together = ('user', 'chapter')

    def __str__(self):
        return f"{self.user} - {self.chapter.title}"


class AssignmentType(models.TextChoices):
    HOMEWORK = 'homework', 'Vazifa'
    ASSESSMENT = 'assessment', 'Sinov'


class SubmissionFormat(models.TextChoices):
    CODE = 'code', 'Kodli amaliyot'
    QUIZ = 'quiz', 'Savol-javob (Test)'


class Assignment(models.Model):
    title = models.CharField(max_length=200, verbose_name="Sarlavha")
    slug = models.SlugField(max_length=200, unique=True, verbose_name="Slug")
    assignment_type = models.CharField(
        max_length=20, choices=AssignmentType.choices, default=AssignmentType.HOMEWORK, verbose_name="Turi"
    )
    submission_format = models.CharField(
        max_length=20, choices=SubmissionFormat.choices, default=SubmissionFormat.QUIZ, verbose_name="Formati"
    )
    course = models.ForeignKey(Course, on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments', verbose_name="Bog'liq kurs")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments', verbose_name="Bo'lim / Fan")
    book = models.ForeignKey(Book, on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments', verbose_name="Biriktirilgan kitob")
    language = models.ForeignKey('laboratory.LabLanguage', on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments', verbose_name="Dasturlash tili")
    
    description = models.TextField(verbose_name="Vazifa sharti va ko'rsatmalar")
    sample_input = models.TextField(blank=True, verbose_name="Namuna kirish (stdin)")
    sample_output = models.TextField(blank=True, verbose_name="Namuna chiqish (stdout)")
    starter_code = models.TextField(blank=True, verbose_name="Boshlang'ich kod (shablon)")
    expected_output = models.TextField(blank=True, verbose_name="Kutilgan natija / To'g'ri javob")
    reference_solution = models.TextField(
        blank=True,
        verbose_name="O'qituvchi etalon funksiyasi / Kod qoidasi",
        help_text="O'quvchi kodini o'qituvchi kiritgan funksiya yoki qoida asosida tekshirish uchun"
    )
    required_function_name = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Majburiy funksiya nomi (masalan: solve)"
    )
    
    forbidden_constructs = models.CharField(
        max_length=300, blank=True, default="",
        verbose_name="Taqiqlangan kalit so'zlar (vergul bilan)"
    )

    xp_reward = models.PositiveIntegerField(default=60, verbose_name="XP mukofoti")
    duration_minutes = models.PositiveIntegerField(
        default=45, verbose_name="Vaqt chegarasi (daqiqa)",
        help_text="Faqat Sinov turida qo'llaniladi. 0 - cheklanmagan."
    )
    max_attempts = models.PositiveIntegerField(
        default=0, verbose_name="Maksimal urinishlar soni",
        help_text="0 - cheklanmagan. Sinovlar uchun 1-3 tavsiya etiladi."
    )
    pass_percent = models.PositiveIntegerField(default=60, verbose_name="O'tish bali (%)")
    is_open = models.BooleanField(default=True, verbose_name="Talabalar uchun ochiqmi")
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Vazifa va Sinov"
        verbose_name_plural = "Vazifalar va Sinovlar"
        ordering = ['order', 'id']

    def __str__(self):
        return f"[{self.get_assignment_type_display()}] {self.title}"

    @property
    def questions_count(self):
        return self.questions.count()

    @property
    def is_timed(self):
        return self.assignment_type == AssignmentType.ASSESSMENT and self.duration_minutes > 0


class AssignmentTestCase(models.Model):
    """Kodli vazifa uchun test keyslar (laboratoriyadagi kabi ochiq va yashirin)."""
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='test_cases', verbose_name="Vazifa")
    stdin = models.TextField(blank=True, verbose_name="Kirish (stdin)")
    expected_output = models.TextField(verbose_name="Kutilgan natija")
    is_hidden = models.BooleanField(default=False, verbose_name="Yashirin")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")

    class Meta:
        verbose_name = "Vazifa test keysi"
        verbose_name_plural = "Vazifa test keyslari"
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.assignment.title} — test #{self.order or self.id}"


class AssignmentStart(models.Model):
    """Vaqt chegarali sinovni talaba qachon boshlaganini serverda saqlaydi (taymerni aldab bo'lmaydi)."""
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='starts')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='assignment_starts')
    started_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('assignment', 'user')
        verbose_name = "Sinov boshlanishi"
        verbose_name_plural = "Sinov boshlanishlari"


class AssignmentQuestion(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='questions', verbose_name="Vazifa/Sinov")
    question_text = models.TextField(verbose_name="Savol matni")
    choice_a = models.CharField(max_length=300, verbose_name="A varianti")
    choice_b = models.CharField(max_length=300, verbose_name="B varianti")
    choice_c = models.CharField(max_length=300, blank=True, verbose_name="C varianti")
    choice_d = models.CharField(max_length=300, blank=True, verbose_name="D varianti")
    correct_choice = models.CharField(
        max_length=10, 
        choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')],
        default='A',
        verbose_name="To'g'ri javob"
    )
    explanation = models.TextField(blank=True, verbose_name="Izoh / Tushuntirish")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")

    class Meta:
        verbose_name = "Vazifa savoli"
        verbose_name_plural = "Vazifa savollari"
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.assignment.title} - Savol #{self.order or self.id}"


class AssignmentSubmission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='submissions', verbose_name="Vazifa")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='assignment_submissions', verbose_name="Talaba")
    code = models.TextField(blank=True, verbose_name="Talaba yozgan kodi")
    answers_json = models.TextField(blank=True, verbose_name="Test javoblari (JSON)")
    score = models.PositiveIntegerField(default=0, verbose_name="To'plangan ball")
    max_score = models.PositiveIntegerField(default=100, verbose_name="Maksimal ball")
    is_passed = models.BooleanField(default=False, verbose_name="O'tdimi")
    feedback = models.TextField(blank=True, verbose_name="Baholash xabari")
    submitted_at = models.DateTimeField(auto_now_add=True, verbose_name="Topshirilgan vaqt")

    class Meta:
        verbose_name = "Talaba topshirgan ishi"
        verbose_name_plural = "Talaba topshirgan ishlari"
        ordering = ['-submitted_at']

    def __str__(self):
        return f"{self.user.phone} - {self.assignment.title} ({self.score}/{self.max_score})"


class ChapterExerciseAnswer(models.Model):
    """
    "Mashqlar": bobdagi «Talaba ishi» topshirig'iga talabaning yozma javobi.
    O'qituvchi o'qib chiqadi va izoh qoldiradi.
    """
    class Status(models.TextChoices):
        SUBMITTED = 'submitted', 'Tekshirilmoqda'
        REVIEWED = 'reviewed', 'Tekshirildi'
        REVISION = 'revision', 'Qayta ishlash kerak'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='exercise_answers')
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='exercise_answers')
    answer_text = models.TextField(verbose_name="Javob")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED, verbose_name="Holati")
    teacher_comment = models.TextField(blank=True, verbose_name="O'qituvchi izohi")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'chapter')
        ordering = ['-updated_at']
        verbose_name = "Mashq javobi"
        verbose_name_plural = "Mashq javoblari"

    def __str__(self):
        return f"{self.user} — {self.chapter.title} ({self.get_status_display()})"
