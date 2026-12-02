from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.utils import timezone

class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra_fields):
        if not phone:
            raise ValueError("Telefon raqami kiritilishi shart")
        phone = phone.strip().replace(" ", "").replace("-", "")
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        user = self.model(phone=phone, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', User.Role.ADMIN)
        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser is_staff=True bo\'lishi shart.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser is_superuser=True bo\'lishi shart.')
        return self.create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        STUDENT = 'student', 'Talaba'
        ADMIN = 'admin', 'Administrator'
        TEACHER = 'teacher', 'O\'qituvchi'

    phone = models.CharField(max_length=20, unique=True, verbose_name="Telefon raqami", db_index=True)
    full_name = models.CharField(max_length=150, verbose_name="F.I.SH", blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT, verbose_name="Roli")
    telegram = models.CharField(max_length=100, blank=True, verbose_name="Telegram")
    avatar = models.FileField(upload_to='avatars/', null=True, blank=True, verbose_name="Surat")
    
    # Progress & Gamification
    streak_days = models.PositiveIntegerField(default=0, verbose_name="Ketma-ket kunlar")
    last_activity_date = models.DateField(null=True, blank=True, verbose_name="Oxirgi faollik sanasi")
    total_study_minutes = models.PositiveIntegerField(default=0, verbose_name="Jami o'qish vaqti (daqiqa)")
    xp = models.PositiveIntegerField(default=0, verbose_name="XP Ballari")
    hide_from_leaderboard = models.BooleanField(default=False, verbose_name="Meni faollar jadvalida ko'rsatma")

    # Django user flags
    is_active = models.BooleanField(default=True, verbose_name="Faol")
    is_staff = models.BooleanField(default=False, verbose_name="Xodim maqomi")
    date_joined = models.DateTimeField(default=timezone.now, verbose_name="Ro'yxatdan o'tgan sana")

    objects = UserManager()

    USERNAME_FIELD = 'phone'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        verbose_name = "Foydalanuvchi"
        verbose_name_plural = "Foydalanuvchilar"
        ordering = ['-date_joined']

    def __str__(self):
        return f"{self.full_name or self.phone} ({self.get_role_display()})"

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_admin_user(self):
        return self.role == self.Role.ADMIN or self.is_staff or self.is_superuser


class UserDevice(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='devices', verbose_name="Foydalanuvchi")
    device_name = models.CharField(max_length=255, verbose_name="Qurilma nomi")
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="IP Manzil")
    user_agent = models.TextField(blank=True, verbose_name="Brauzer ma'lumoti")
    session_key = models.CharField(max_length=40, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Birinchi kirish")
    last_active = models.DateTimeField(auto_now=True, verbose_name="Oxirgi faollik")

    class Meta:
        verbose_name = "Foydalanuvchi qurilmasi"
        verbose_name_plural = "Foydalanuvchi qurilmalari"
        ordering = ['-last_active']

    def __str__(self):
        return f"{self.user.phone} - {self.device_name}"


class Badge(models.Model):
    slug = models.SlugField(max_length=50, unique=True, verbose_name="Identifikator")
    name = models.CharField(max_length=100, verbose_name="Nishon nomi")
    description = models.TextField(verbose_name="Tavsif")
    icon = models.CharField(max_length=50, default="bi-award", verbose_name="Belgi (Bootstrap icon)")
    target_count = models.PositiveIntegerField(default=1, verbose_name="Kerakli soni")
    category = models.CharField(max_length=50, default="general", verbose_name="Kategoriya")

    class Meta:
        verbose_name = "Nishon"
        verbose_name_plural = "Nishonlar"

    def __str__(self):
        return self.name


class UserBadge(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='badges', verbose_name="Foydalanuvchi")
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name='user_badges', verbose_name="Nishon")
    current_progress = models.PositiveIntegerField(default=0, verbose_name="Joriy progress")
    is_unlocked = models.BooleanField(default=False, verbose_name="Ochilganmi")
    unlocked_at = models.DateTimeField(null=True, blank=True, verbose_name="Ochilgan vaqti")

    class Meta:
        verbose_name = "Talaba nishoni"
        verbose_name_plural = "Talaba nishonlari"
        unique_together = ('user', 'badge')

    def __str__(self):
        return f"{self.user.phone} - {self.badge.name}"


class DailyActivity(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activities', verbose_name="Foydalanuvchi")
    date = models.DateField(default=timezone.now, verbose_name="Sana", db_index=True)
    minutes_spent = models.PositiveIntegerField(default=0, verbose_name="Sarflangan daqiqa")
    chapters_read = models.PositiveIntegerField(default=0, verbose_name="O'qilgan boblar")
    problems_solved = models.PositiveIntegerField(default=0, verbose_name="Yechilgan masalalar")

    class Meta:
        verbose_name = "Kunlik faollik"
        verbose_name_plural = "Kunlik faolliklar"
        unique_together = ('user', 'date')
        ordering = ['-date']

    def __str__(self):
        return f"{self.user.phone} - {self.date} ({self.minutes_spent} daq)"


class XPEvent(models.Model):
    """
    Har bir XP berilishi alohida yoziladi. Faollar jadvalining "Haftalik" va "Oylik"
    ko'rinishlari aynan shu davrda to'plangan XP bo'yicha hisoblanadi.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='xp_events')
    amount = models.IntegerField(verbose_name="XP")
    reason = models.CharField(max_length=40, verbose_name="Sabab")
    object_id = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "XP hodisasi"
        verbose_name_plural = "XP hodisalari"
        indexes = [models.Index(fields=['user', 'created_at'])]

    def __str__(self):
        return f"{self.user.phone}: +{self.amount} ({self.reason})"
