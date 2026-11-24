from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import User
from apps.courses.models import (
    Section, Course, Book, Chapter, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, AssignmentType, SubmissionFormat
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.results.models import Submission, UserTaskProgress, SubmissionStatus


class TestFlowCAdminAndTasks(TestCase):
    """
    Ssenariy C:
    1. Admin yangi boshqaruv paneli orqali kitob, bob, laboratoriya mashqi va vazifa/sinov yaratadi.
    2. Qoralama va nashr qilingan holatlar to'g'ri ishlaydi (talabaga faqat nashr qilingani ko'rinadi).
    3. Oddiy talaba boshqaruv paneliga kirganda server kirishni rad etadi (HTTP 403 Forbidden).
    4. Talaba masalani birinchi ochganda muharrir bo'sh ochiladi, Run va Submit alohida ishlaydi.
    5. Savol-javob test vazifasi to'g'ri baholanadi.
    6. Eski /sinov/ havolasi to'g'ri ishlaydi.
    """
    def setUp(self):
        self.client_admin = Client()
        self.client_student = Client()
        self.client_guest = Client()

        self.admin = User.objects.create_superuser(
            phone="+998990001122",
            password="Admin123!Password",
            full_name="Bosh Nazoratchi"
        )
        self.client_admin.force_login(self.admin)

        self.student = User.objects.create_user(
            phone="+998991112233",
            password="Talaba123!Password",
            full_name="Talaba Jasur"
        )
        self.client_student.force_login(self.student)

        self.section = Section.objects.create(name="Python Dasturlash", slug="python-dasturlash")
        self.lang, _ = LabLanguage.objects.get_or_create(code="python", defaults={"name": "Python 3.13"})

    def test_student_forbidden_from_admin_management_panel(self):
        """Oddiy talaba boshqaruv manzilini qo'lda kiritganda server 403 Forbidden qaytaradi"""
        resp_dashboard = self.client_student.get('/boshqaruv/')
        self.assertEqual(resp_dashboard.status_code, 403)

        resp_books = self.client_student.get('/boshqaruv/kitoblar/')
        self.assertEqual(resp_books.status_code, 403)

        resp_lab = self.client_student.get('/boshqaruv/laboratoriya/')
        self.assertEqual(resp_lab.status_code, 403)

        resp_asg = self.client_student.get('/boshqaruv/vazifalar/')
        self.assertEqual(resp_asg.status_code, 403)

    def test_admin_creates_book_chapter_and_draft_vs_published(self):
        """Admin kitob va bob yaratadi, qoralama talabaga ko'rinmaydi, nashr qilingach ko'rinadi"""
        # 1. Admin qoralama kitob yaratadi
        resp_post = self.client_admin.post('/boshqaruv/kitoblar/yangi/', {
            'title': "Neyron Tarmoqlari",
            'slug': "neyron-tarmoqlari",
            'section': self.section.id,
            'description': "Chuqur o'rganish va modellar",
            'status': 'draft',
            'is_public_free': 'on'
        })
        self.assertEqual(resp_post.status_code, 302)
        book = Book.objects.get(slug='neyron-tarmoqlari')
        self.assertEqual(book.status, ContentStatus.DRAFT)

        # 2. Talaba katalogda qoralama kitobni ko'rmaydi
        resp_cat = self.client_student.get('/')
        self.assertNotContains(resp_cat, "Neyron Tarmoqlari")

        # 3. Admin kitobni nashr qiladi va bob qo'shadi
        self.client_admin.post(f'/boshqaruv/kitoblar/{book.slug}/tahrirlash/', {
            'title': "Neyron Tarmoqlari",
            'slug': "neyron-tarmoqlari",
            'section': self.section.id,
            'description': "Chuqur o'rganish va modellar",
            'status': 'published',
            'is_public_free': 'on'
        })
        book.refresh_from_db()
        self.assertEqual(book.status, ContentStatus.PUBLISHED)

        # Bob yaratish
        self.client_admin.post(f'/boshqaruv/kitoblar/{book.slug}/boblar/yangi/', {
            'title': "Perseptron va aktivatsiya",
            'slug': "1-perseptron",
            'chapter_number': 1,
            'content': "Perseptron sun'iy neyronning eng sodda modeli hisoblanadi.",
            'summary': "Perseptron - neyron asosi",
            'status': 'published',
            'is_free_preview': 'on'
        })

        # 4. Talaba katalogda va o'qishda kitob va bobni topadi
        resp_cat2 = self.client_student.get('/')
        self.assertContains(resp_cat2, "Neyron Tarmoqlari")

        resp_ch = self.client_student.get(f'/oqish/{book.slug}/1-perseptron/')
        self.assertEqual(resp_ch.status_code, 200)
        self.assertContains(resp_ch, "Perseptron va aktivatsiya")

    def test_admin_creates_lab_task_and_student_executes_empty_editor_flow(self):
        """Admin laboratoriya mashqi yaratadi, talaba bo'sh muharrir bilan ochadi, Run va Submit qiladi"""
        # 1. Admin yangi mashq va 2 ta test keys yaratadi
        resp_lab_create = self.client_admin.post('/boshqaruv/laboratoriya/yangi/', {
            'title': "Kvadratni hisoblash",
            'slug': "kvadrat-hisoblash",
            'language': self.lang.id,
            'section': self.section.id,
            'difficulty': 'easy',
            'task_format': 'code_writing',
            'xp_reward': 20,
            'description': "Berilgan n sonining kvadratini hisoblang.",
            'stdin_1': "5",
            'stdout_1': "25",
            'stdin_2': "9",
            'stdout_2': "81",
            'status': 'published'
        })
        self.assertEqual(resp_lab_create.status_code, 302)

        task = LabTask.objects.get(slug='kvadrat-hisoblash')
        self.assertEqual(task.test_cases.count(), 2)

        # 2. Talaba sahifani birinchi marta ochadi: muharrir BO'SH bo'lishi shart
        resp_detail = self.client_student.get(f'/lab/{task.slug}/')
        self.assertEqual(resp_detail.status_code, 200)
        self.assertEqual(resp_detail.context['current_code'], "")
        self.assertEqual(resp_detail.context['attempts_count'], 0)

        # 3. Talaba Run qiladi (maxsus stdin bilan) -> urinishlar soni oshmaydi
        resp_run = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "n = int(input())\nprint(n * n)", 'action': 'run', 'custom_stdin': '12'},
            content_type='application/json'
        )
        self.assertEqual(resp_run.status_code, 200)
        run_data = resp_run.json()
        self.assertTrue(run_data['ok'])
        self.assertEqual(run_data['stdout'].strip(), "144")

        # Urinishlar soni oshmaganligini tekshirish
        progress = UserTaskProgress.objects.filter(user=self.student, task=task).first()
        attempts = progress.attempts_count if progress else 0
        self.assertEqual(attempts, 0)

        # 4. Talaba to'g'ri kodni Submit (Yuborish) qiladi -> rasmiy baholanadi
        resp_submit = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "n = int(input())\nprint(n * n)", 'action': 'submit'},
            content_type='application/json'
        )
        self.assertEqual(resp_submit.status_code, 200)
        sub_data = resp_submit.json()
        self.assertTrue(sub_data['ok'])
        self.assertTrue(sub_data['is_passed'])
        self.assertEqual(sub_data['passed_count'], 2)

        # Endi urinish soni 1 bo'ladi va is_solved=True
        progress = UserTaskProgress.objects.get(user=self.student, task=task)
        self.assertEqual(progress.attempts_count, 1)
        self.assertTrue(progress.is_solved)

    def test_quiz_assignment_flow_and_old_sinov_route(self):
        """Vazifalar bo'limida savol-javob topshirish va eski /sinov/ marshrutini tekshirish"""
        # 1. Admin yangi sinov yaratadi
        resp_create = self.client_admin.post('/boshqaruv/vazifalar/yangi/', {
            'title': "Algoritmlar Nazariyasi Sinovi",
            'slug': "algo-test",
            'assignment_type': 'assessment',
            'submission_format': 'quiz',
            'section': self.section.id,
            'description': "Murakkablik nazariyasi bo'yicha yakuniy sinov.",
            'xp_reward': 100,
            'status': 'published',
            'q_text': "Binar qidiruv algoritmining vaqt murakkabligi nima?",
            'choice_a': "O(log n)",
            'choice_b': "O(n)",
            'choice_c': "O(n^2)",
            'choice_d': "O(1)",
            'correct_choice': "A",
            'explanation': "Binar qidiruv har bir qadamda qidiruv sohasini 2 marta qisqartiradi."
        })
        self.assertEqual(resp_create.status_code, 302)

        asg = Assignment.objects.get(slug='algo-test')
        question = asg.questions.first()

        # 2. Talaba eski /sinov/ havolasini ochadi va sinov materialini topadi
        resp_old_sinov = self.client_student.get('/sinov/')
        self.assertEqual(resp_old_sinov.status_code, 200)
        self.assertContains(resp_old_sinov, "Algoritmlar Nazariyasi Sinovi")

        # 3. Talaba sinovni ochadi va to'g'ri javobni topshiradi
        resp_detail = self.client_student.get(f'/vazifa/{asg.slug}/')
        self.assertEqual(resp_detail.status_code, 200)

        resp_submit = self.client_student.post(
            f'/vazifa/{asg.slug}/bajarish/',
            data={'answers': {str(question.id): 'A'}},
            content_type='application/json'
        )
        self.assertEqual(resp_submit.status_code, 200)
        submit_data = resp_submit.json()
        self.assertTrue(submit_data['ok'])
        self.assertEqual(submit_data['score'], 100)
        self.assertTrue(submit_data['is_passed'])
