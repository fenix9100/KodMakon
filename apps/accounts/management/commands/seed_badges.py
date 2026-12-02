from django.core.management.base import BaseCommand
from apps.accounts.models import User
from apps.accounts.gamification import DEFAULT_BADGES, ensure_default_badges


class Command(BaseCommand):
    help = "13 ta standart nishonni bazaga yuklaydi va kerak bo'lsa admin hisobini tayyorlaydi"

    def add_arguments(self, parser):
        parser.add_argument(
            '--init-admin', action='store_true',
            help="Asosiy administrator (+998000000000) hisobini yaratish yoki yangilash.",
        )

    def handle(self, *args, **options):
        created_count = ensure_default_badges(update_existing=True)
        self.stdout.write(self.style.SUCCESS(f"{created_count} ta yangi nishon yaratildi (Jami: {len(DEFAULT_BADGES)})."))
        if not options.get('init_admin'):
            return

        admin_user, _ = User.objects.update_or_create(
            phone="+998000000000",
            defaults={
                "full_name": "Administrator",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        admin_user.set_password("Admin123!")
        admin_user.save()
        self.stdout.write(self.style.SUCCESS("Administrator hisobi tayyorlandi: +998000000000"))
