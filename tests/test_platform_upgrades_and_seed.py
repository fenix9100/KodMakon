import json
from io import StringIO
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, Client

from apps.accounts.models import User
from apps.courses.models import (
    Book, Chapter, Material, LearningPath, LearningPathStep,
    Assignment, AssignmentQuestion, AssignmentSubmission,
    UserChapterProgress, UserMaterialProgress,
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.sandbox.runner import execute_task_code, run_javascript_code


class PlatformUpgradesAndSeedTests(TestCase):
    def setUp(self):
        self.client = Client()
        call_command('seed_demo_data', reset=True, yes_i_know=True, no_backup=True, stdout=StringIO())

    def test_1_seed_demo_data_requires_confirmation_on_reset(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo_data', reset=True, no_backup=True, stdout=StringIO())

    def test_2_seed_demo_data_is_strictly_idempotent(self):
        counts_before = {
            'users': User.objects.count(),
            'languages': LabLanguage.objects.count(),
            'books': Book.objects.count(),
            'chapters': Chapter.objects.count(),
            'materials': Material.objects.count(),
            'paths': LearningPath.objects.count(),
            'steps': LearningPathStep.objects.count(),
            'labs': LabTask.objects.count(),
            'test_cases': TaskTestCase.objects.count(),
            'assignments': Assignment.objects.count(),
            'questions': AssignmentQuestion.objects.count(),
        }

        # Qayta ishga tushirish — bitta ham dublikat chiqmasligi shart!
        call_command('seed_demo_data', stdout=StringIO())

        counts_after = {
            'users': User.objects.count(),
            'languages': LabLanguage.objects.count(),
            'books': Book.objects.count(),
            'chapters': Chapter.objects.count(),
            'materials': Material.objects.count(),
            'paths': LearningPath.objects.count(),
            'steps': LearningPathStep.objects.count(),
            'labs': LabTask.objects.count(),
            'test_cases': TaskTestCase.objects.count(),
            'assignments': Assignment.objects.count(),
            'questions': AssignmentQuestion.objects.count(),
        }

        self.assertEqual(counts_before, counts_after)
        self.assertEqual(counts_after['languages'], 6)
        self.assertEqual(counts_after['books'], 7)
        self.assertEqual(counts_after['paths'], 3)
        self.assertEqual(counts_after['labs'], 18)
        self.assertEqual(counts_after['assignments'], 12)
        self.assertEqual(counts_after['users'], 3)

        # Har bir ochiq litsenziyali kitobda muallif, litsenziya va rasmiy URL mavjud
        for b in Book.objects.all():
            self.assertTrue(b.author, f"Muallif kiritilmagan: {b.title}")
            self.assertTrue(b.license_name, f"Litsenziya kiritilmagan: {b.title}")
            self.assertTrue(b.source_url.startswith('https://'), f"Rasmiy havola noto'g'ri: {b.title}")

    def test_3_real_python_js_sql_lab_solutions_pass_sandbox(self):
        # Python (3 ta), JavaScript/Node.js (3 ta), SQL (3 ta) — hammasi haqiqiy sandboxda 100% o'tishi kerak!
        for slug in [
            'py-sum-two', 'py-palindrome', 'py-fibonacci-nth',
            'js-sum-two', 'js-array-max', 'js-word-count',
            'sql-tashkent-students', 'sql-course-counts', 'sql-top-grades',
        ]:
            task = LabTask.objects.get(slug=slug)
            res = execute_task_code(task=task, code=task.sample_solution, is_submit=True)
            self.assertTrue(
                res['is_passed'],
                f"Lab '{slug}' etalon yechimi o'tmadi: {res}"
            )
            self.assertEqual(res['status'], 'accepted')

        # JS sandbox xavfsizligi
        sec_res = run_javascript_code("require('child_process').execSync('whoami')")
        self.assertFalse(sec_res.is_passed)
        self.assertIn("Xavfsizlik qoidasi", sec_res.error_message)

    def test_4_scroll_based_chapter_completion_and_book_locking(self):
        student = User.objects.get(phone='+998902000001')
        self.client.force_login(student)

        tp_book = Book.objects.get(slug='think-python-3e')
        first_ch = tp_book.chapters.order_by('chapter_number').first()

        # Bobni shunchaki GET bilan ochish uni tugatilgan qilmasligi kerak!
        resp_ch = self.client.get(f'/oqish/{tp_book.slug}/{first_ch.slug}/')
        self.assertEqual(resp_ch.status_code, 200)
        self.assertContains(resp_ch, 'Allen B. Downey')
        self.assertContains(resp_ch, 'https://greenteapress.com/wp/think-python/')

        prog = UserChapterProgress.objects.get(user=student, chapter=first_ch)
        self.assertFalse(prog.is_completed)

        # Kitobga biriktirilgan 'py-palindrome' hali qulflangan (403)
        self.assertEqual(self.client.get('/lab/py-palindrome/').status_code, 403)

    def test_5_student_cabinet_results_search_catalog_and_admin_filters(self):
        student_active = User.objects.get(phone='+998902000002')
        self.client.force_login(student_active)

        # Katalog filtrlari (til + muallif qidiruvi)
        resp_cat = self.client.get('/?til=javascript')
        self.assertEqual(resp_cat.status_code, 200)
        self.assertContains(resp_cat, 'Eloquent JavaScript')
        self.assertContains(resp_cat, 'Marijn Haverbeke')

        # Global qidiruv (kitoblar, boblar, materiallar, o'quv yo'llari, lablar, vazifalar)
        resp_search = self.client.get('/qidiruv/?q=JavaScript')
        self.assertEqual(resp_search.status_code, 200)
        self.assertContains(resp_search, 'Eloquent JavaScript')
        self.assertContains(resp_search, 'JavaScript &amp; Node.js Web Dasturlash')

        # Kabinetda o'quv yo'llari va progress ko'rinadi
        resp_cab = self.client.get('/kabinet/')
        self.assertEqual(resp_cab.status_code, 200)
        self.assertContains(resp_cab, "O'quv yo'llarim")
        self.assertContains(resp_cab, "Python Backend va Ma")

        # Natijalarim sahifasida ham Lab, ham Vazifa natijalari ko'rinadi
        resp_res = self.client.get('/natijalarim/')
        self.assertEqual(resp_res.status_code, 200)
        self.assertContains(resp_res, "Python: Ikki son yig")
        self.assertContains(resp_res, "Python asoslari va ma")

        # Admin filtrlari
        admin = User.objects.get(phone='+998901000001')
        self.client.force_login(admin)
        js_lang = LabLanguage.objects.get(code='javascript')
        resp_admin_labs = self.client.get(f'/boshqaruv/laboratoriya/?til={js_lang.id}')
        self.assertEqual(resp_admin_labs.status_code, 200)
        self.assertContains(resp_admin_labs, 'JS: Ikki son yig')

        resp_admin_asg = self.client.get('/boshqaruv/vazifalar/?tur=assessment')
        self.assertEqual(resp_admin_asg.status_code, 200)
        self.assertContains(resp_admin_asg, 'Yakuniy')
