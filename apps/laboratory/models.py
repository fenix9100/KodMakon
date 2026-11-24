from django.db import models
from apps.courses.models import Section, Chapter, ContentStatus

class LabLanguage(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Faol va tayyor'
        COMING_SOON = 'coming_soon', 'Rejalashtirilgan / Ulash kutilmoqda'
        MAINTENANCE = 'maintenance', 'Ta\'mirlanmoqda'

    code = models.CharField(max_length=30, unique=True, verbose_name="Til kodi (masalan: python, cpp, sql, java)")
    name = models.CharField(max_length=50, verbose_name="Nomi (masalan: Python 3.13, C++17, PostgreSQL/SQLite)")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, verbose_name="Holati")
    version_info = models.CharField(max_length=100, blank=True, verbose_name="Versiya ma'lumoti")
    editor_mode = models.CharField(max_length=30, default="python", verbose_name="CodeMirror rejimi (python, clike, sql)")
    description = models.TextField(blank=True, verbose_name="Tavsif")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")

    class Meta:
        verbose_name = "Laboratoriya dasturlash tili"
        verbose_name_plural = "Laboratoriya dasturlash tillari"
        ordering = ['order', 'name']

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"


class LabTask(models.Model):
    class Difficulty(models.TextChoices):
        EASY = 'easy', 'Oson'
        MEDIUM = 'medium', 'O\'rta'
        HARD = 'hard', 'Qiyin'

    class Format(models.TextChoices):
        CODE_WRITING = 'code_writing', 'Kod yozish'
        FIND_BUG = 'find_bug', 'Xatoni top'
        FILL_BLANK = 'fill_blank', 'Bo\'shliqni to\'ldir'
        PREDICT_OUTPUT = 'predict_output', 'Natijani ayt'
        MULTIPLE_CHOICE = 'multiple_choice', 'Test'
        REORDER = 'reorder', 'Tartibga sol'
        WRITE_TEST = 'write_test', 'Test yozing'

    title = models.CharField(max_length=200, verbose_name="Masala nomi")
    slug = models.SlugField(max_length=200, unique=True, verbose_name="Slug")
    language = models.ForeignKey(LabLanguage, on_delete=models.CASCADE, related_name='tasks', verbose_name="Dasturlash tili")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='lab_tasks', verbose_name="Bo'lim/Yo'nalish")
    chapter = models.ForeignKey(Chapter, on_delete=models.SET_NULL, null=True, blank=True, related_name='lab_tasks', verbose_name="Bog'liq bob")
    
    difficulty = models.CharField(max_length=20, choices=Difficulty.choices, default=Difficulty.EASY, verbose_name="Qiyinlik darajasi")
    task_format = models.CharField(max_length=30, choices=Format.choices, default=Format.CODE_WRITING, verbose_name="Masala formati")
    xp_reward = models.PositiveIntegerField(default=10, verbose_name="XP mukofoti")
    
    description = models.TextField(verbose_name="Masala sharti")
    starter_code = models.TextField(blank=True, verbose_name="Boshlang'ich kod")
    sample_solution = models.TextField(blank=True, verbose_name="Namuna yechim (faqat 3 urinishdan keyin yoki yechilganda ko'rinadi)")
    
    # Maslahatlar (Hints)
    hint_1 = models.CharField(max_length=500, blank=True, verbose_name="1-maslahat")
    hint_2 = models.CharField(max_length=500, blank=True, verbose_name="2-maslahat")
    
    # SQL va maxsus vazifalar uchun
    sql_schema_info = models.TextField(blank=True, verbose_name="Baza sxemasi (SQL uchun)")
    sql_check_order = models.BooleanField(default=False, verbose_name="Qatorlar tartibi shartmi (SQL ORDER BY)")
    
    status = models.CharField(max_length=20, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED, verbose_name="Holati")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Laboratoriya masalasi"
        verbose_name_plural = "Laboratoriya masalalari"
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.title} ({self.language.name} - {self.get_difficulty_display()})"


class TaskTestCase(models.Model):
    task = models.ForeignKey(LabTask, on_delete=models.CASCADE, related_name='test_cases', verbose_name="Masala")
    stdin = models.TextField(blank=True, verbose_name="Kirish ma'lumoti (stdin)")
    expected_output = models.TextField(verbose_name="Kutilgan natija (stdout yoki jadval)")
    is_hidden = models.BooleanField(default=False, verbose_name="Yashirin testmi (faqat Yuborishda tekshiriladi)")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartibi")

    class Meta:
        verbose_name = "Test holati"
        verbose_name_plural = "Test holatlari"
        ordering = ['order', 'id']

    def __str__(self):
        test_type = "Yashirin" if self.is_hidden else "Ochiq"
        return f"{self.task.title} - Test #{self.order or self.id} ({test_type})"
