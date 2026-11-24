"""
Django management command: check_database
Amaldagi ma'lumotlar bazasi turini, konfiguratsiyasini va ulanish holatini
parollar hamda maxfiy kalitlarni oshkor qilmagan holda xavfsiz tekshiradi.
"""
from django.core.management.base import BaseCommand
from django.conf import settings
from django.db import connection
from django.db.utils import OperationalError

class Command(BaseCommand):
    help = "Amaldagi ma'lumotlar bazasi ulanishi va konfiguratsiyasini xavfsiz tekshiradi"

    def handle(self, *args, **options):
        db_conf = settings.DATABASES.get('default', {})
        engine = db_conf.get('ENGINE', 'Noma\'lum')
        name = str(db_conf.get('NAME', 'Noma\'lum'))
        host = db_conf.get('HOST', '127.0.0.1') or '127.0.0.1'
        port = db_conf.get('PORT', '') or 'standart'
        is_sqlite = 'sqlite' in engine.lower()

        self.stdout.write(self.style.MIGRATE_HEADING("=== MA'LUMOTLAR BAZASI HOLATI TEKSHIRUVI ==="))
        self.stdout.write(f"Drayver (Engine): {engine}")
        self.stdout.write(f"Baza nomi:       {name}")
        if not is_sqlite:
            self.stdout.write(f"Host va Port:    {host}:{port}")
        self.stdout.write(f"Baza turi:       {'SQLite (Lokal fayl)' if is_sqlite else 'PostgreSQL (Relyatsion server)'}")

        # Test database connection
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1;")
                row = cursor.fetchone()
                if row and row[0] == 1:
                    self.stdout.write(self.style.SUCCESS(
                        "\n[NATIJA] Ma'lumotlar bazasiga ulanish MUVAFFAQIYATLI o'rnatildi! ✅"
                    ))
        except OperationalError as e:
            self.stdout.write(self.style.ERROR(
                f"\n[XATOLIK] Bazasiga ulanib bo'lmadi: {str(e)}\n"
                "PostgreSQL xizmati ishga tushirilganligini va .env dagi parametrlar to'g'riligini tekshiring."
            ))
            raise SystemExit(1)
        except Exception as e:
            self.stdout.write(self.style.ERROR(
                f"\n[XATOLIK] Kutilmagan xatolik: {type(e).__name__} - {str(e)}"
            ))
            raise SystemExit(1)
