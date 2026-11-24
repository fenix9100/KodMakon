from django.core.management.base import BaseCommand
from apps.accounts.models import Badge, User

DEFAULT_BADGES = [
    {"slug": "first_step", "name": "Birinchi qadam", "description": "Birinchi bobni oching", "target_count": 1, "icon": "bi-flag"},
    {"slug": "ten_chapters", "name": "10 bob", "description": "10 ta bob o'qing", "target_count": 10, "icon": "bi-book"},
    {"slug": "whole_book", "name": "Butun kitob", "description": "Kitobning hamma boblarini o'qing", "target_count": 32, "icon": "bi-journal-check"},
    {"slug": "streak_3", "name": "3 kun ketma-ket", "description": "3 kun to'xtamay o'qing", "target_count": 3, "icon": "bi-fire"},
    {"slug": "streak_7", "name": "Bir hafta to'xtamay", "description": "7 kun ketma-ket o'qing", "target_count": 7, "icon": "bi-lightning-charge"},
    {"slug": "streak_30", "name": "Bir oy to'xtamay", "description": "30 kun ketma-ket o'qing", "target_count": 30, "icon": "bi-trophy"},
    {"slug": "first_problem", "name": "Birinchi masala", "description": "Laboratoriyada 1 masala yeching", "target_count": 1, "icon": "bi-code-slash"},
    {"slug": "ten_problems", "name": "10 masala", "description": "10 ta lab masala yeching", "target_count": 10, "icon": "bi-check2-circle"},
    {"slug": "fifty_problems", "name": "50 masala", "description": "50 ta lab masala yeching", "target_count": 50, "icon": "bi-stars"},
    {"slug": "homework_1", "name": "Uy vazifasi", "description": "Birinchi uy vazifasini topshiring", "target_count": 1, "icon": "bi-pencil-square"},
    {"slug": "top_student", "name": "A'lochi", "description": "Kamida 3 vazifada 90% ball", "target_count": 90, "icon": "bi-mortarboard"},
    {"slug": "ten_exercises", "name": "10 mashq", "description": "10 ta mashqqa javob yozing", "target_count": 10, "icon": "bi-file-text"},
    {"slug": "ten_hours", "name": "10 soat", "description": "Jami 10 soat o'qing", "target_count": 10, "icon": "bi-clock-history"},
]

class Command(BaseCommand):
    help = "PySphere uslubidagi 13 ta standart nishonni bazaga yuklaydi"

    def handle(self, *args, **options):
        created_count = 0
        for b in DEFAULT_BADGES:
            obj, created = Badge.objects.get_or_create(
                slug=b["slug"],
                defaults={
                    "name": b["name"],
                    "description": b["description"],
                    "target_count": b["target_count"],
                    "icon": b["icon"],
                }
            )
            if created:
                created_count += 1
        self.stdout.write(self.style.SUCCESS(f"{created_count} ta yangi nishon yaratildi (Jami: {len(DEFAULT_BADGES)})."))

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
