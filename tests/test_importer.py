from io import StringIO
from django.test import TestCase
from django.core.management import call_command
from apps.courses.models import Section, Book, Chapter
from apps.laboratory.models import LabTask, TaskTestCase
from apps.accounts.models import User

class TestLegacyImporter(TestCase):
    """
    Management command: import_legacy_data testlari.
    - --dry-run tekshiruvi.
    - Idempotensiya (takror ishga tushirishda dublikat yaratmaslik).
    - Bog'lanishlarning saqlanishi.
    """
    def test_importer_dry_run_does_not_modify_database(self):
        out = StringIO()
        call_command('import_legacy_data', '--file', 'data/legacy_sample.json', '--dry-run', stdout=out)
        output = out.getvalue()
        self.assertIn("DRY-RUN", output)

        # Bazada hech narsa saqlanmagan bo'lishi kerak
        self.assertEqual(Section.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)
        self.assertEqual(LabTask.objects.count(), 0)

    def test_importer_real_run_and_idempotency(self):
        # 1-marta ishga tushirish (Real import)
        out1 = StringIO()
        call_command('import_legacy_data', '--file', 'data/legacy_sample.json', stdout=out1)
        
        sections_count_1 = Section.objects.count()
        books_count_1 = Book.objects.count()
        tasks_count_1 = LabTask.objects.count()

        self.assertGreater(sections_count_1, 0)
        self.assertGreater(books_count_1, 0)
        self.assertGreater(tasks_count_1, 0)

        # 2-marta aynan shu fayl bilan qayta ishga tushirish (Idempotency)
        out2 = StringIO()
        call_command('import_legacy_data', '--file', 'data/legacy_sample.json', stdout=out2)
        output2 = out2.getvalue()

        # Dublikatlar yaratilmaganini tekshirish
        self.assertEqual(Section.objects.count(), sections_count_1)
        self.assertEqual(Book.objects.count(), books_count_1)
        self.assertEqual(LabTask.objects.count(), tasks_count_1)
        self.assertIn("O'tkazildi", output2)
