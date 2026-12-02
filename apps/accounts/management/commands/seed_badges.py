from django.core.management.base import BaseCommand
from apps.accounts.models import Badge, User
from apps.accounts.gamification import DEFAULT_BADGES, ensure_default_badges

class Command(BaseCommand):
    help = "13 ta standart nishonni bazaga yuklaydi"

    def add_arguments(self, parser):
        parser.add_argument(
            '--demo-users', action='store_true',
            help="Demo admin (+998990001122) va talaba (+998991112233) hisoblarini ham yaratish. "
                 "FAQAT lokal sinov uchun - production'da ishlatmang!",
        )

    def handle(self, *args, **options):
        created_count = ensure_default_badges(update_existing=True)
        self.stdout.write(self.style.SUCCESS(f"{created_count} ta yangi nishon yaratildi (Jami: {len(DEFAULT_BADGES)})."))
        if not options.get('demo_users'):
            self.stdout.write("Demo foydalanuvchilar yaratilmadi (kerak bo'lsa --demo-users bayrog'ini qo'shing).")
            return

        # Create default admin user if not exists
        admin_user, admin_created = User.objects.get_or_create(
            phone="+998990001122",
            defaults={
                "full_name": "Universitet Administratori",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
            }
        )
        if admin_created:
            admin_user.set_password("Admin123!")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("Boshlang'ich admin yaratildi: +998990001122 / Admin123!"))

        # Create demo student if not exists
        student_user, student_created = User.objects.get_or_create(
            phone="+998991112233",
            defaults={
                "full_name": "Akbar Talaba",
                "role": User.Role.STUDENT,
                "xp": 10,
                "streak_days": 1,
            }
        )
        if student_created:
            student_user.set_password("Talaba123!")
            student_user.save()
            self.stdout.write(self.style.SUCCESS("Demo talaba yaratildi: +998991112233 / Talaba123!"))
