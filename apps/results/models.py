from django.db import models
from django.conf import settings
from apps.laboratory.models import LabTask

class SubmissionStatus(models.TextChoices):
    ACCEPTED = 'accepted', 'Qabul qilindi'
    WRONG_ANSWER = 'wrong_answer', 'Noto\'g\'ri natija'
    COMPILATION_ERROR = 'compilation_error', 'Kompilyatsiya xatosi'
    RUNTIME_ERROR = 'runtime_error', 'Ijro xatosi (Runtime error)'
    TIME_LIMIT_EXCEEDED = 'time_limit_exceeded', 'Vaqt chegarasidan oshdi'
    MEMORY_LIMIT_EXCEEDED = 'memory_limit_exceeded', 'Xotira chegarasidan oshdi'
    RUNTIME_UNAVAILABLE = 'runtime_unavailable', 'Ijro muhiti mavjud emas'
    NO_TESTS = 'no_tests', 'Test keyslar kiritilmagan'


class Submission(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='submissions', verbose_name="Talaba")
    task = models.ForeignKey(LabTask, on_delete=models.CASCADE, related_name='submissions', verbose_name="Masala")
    code = models.TextField(verbose_name="Yuborilgan kod")
    status = models.CharField(max_length=30, choices=SubmissionStatus.choices, default=SubmissionStatus.WRONG_ANSWER, verbose_name="Holati")
    is_passed = models.BooleanField(default=False, verbose_name="O'tdimi")
    
    # Ijro ma'lumotlari
    compiler_output = models.TextField(blank=True, verbose_name="Kompilyator xabari (C++ uchun alohida)")
    stdout = models.TextField(blank=True, verbose_name="Dastur chiqishi (stdout)")
    stderr = models.TextField(blank=True, verbose_name="Xatolik xabari (stderr)")
    execution_time_ms = models.PositiveIntegerField(default=0, verbose_name="Ijro vaqti (ms)")
    
    passed_tests_count = models.PositiveIntegerField(default=0, verbose_name="O'tgan testlar soni")
    total_tests_count = models.PositiveIntegerField(default=0, verbose_name="Jami testlar soni")
    
    is_run_only = models.BooleanField(default=False, verbose_name="Faqat yugurtirishmi (Run)")
    submitted_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="Yuborilgan vaqt")

    class Meta:
        verbose_name = "Yuborilgan yechim"
        verbose_name_plural = "Yuborilgan yechimlar"
        ordering = ['-submitted_at']

    def __str__(self):
        return f"{self.user.phone} - {self.task.title} - {self.get_status_display()}"


class UserTaskProgress(models.Model):
    """
    Talabaning har bir masala bo'yicha umumiy yig'ma holati.
    Bitta mashqni 3 marta topshirsa:
    attempts_count = 3, is_solved = True (agar kamida 1 marta to'g'ri topshirgan bo'lsa).
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='task_progresses')
    task = models.ForeignKey(LabTask, on_delete=models.CASCADE, related_name='user_progresses')
    is_solved = models.BooleanField(default=False, verbose_name="Yechilganmi")
    attempts_count = models.PositiveIntegerField(default=0, verbose_name="Urinishlar soni")
    last_submission = models.ForeignKey(Submission, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    first_solved_at = models.DateTimeField(null=True, blank=True, verbose_name="Birinchi yechilgan vaqt")
    solution_viewed = models.BooleanField(default=False, verbose_name="Namuna yechimni ko'rganmi")
    solution_viewed_at = models.DateTimeField(null=True, blank=True, verbose_name="Namuna yechim ko'rilgan vaqt")
    last_attempt_at = models.DateTimeField(auto_now=True, verbose_name="Oxirgi urinish vaqti")

    class Meta:
        verbose_name = "Talaba masala progressi"
        verbose_name_plural = "Talaba masala progresslari"
        unique_together = ('user', 'task')
        ordering = ['-last_attempt_at']

    def __str__(self):
        holat = "Yechildi" if self.is_solved else "Yechilmagan"
        return f"{self.user.phone} - {self.task.title}: {self.attempts_count} urinish ({holat})"
