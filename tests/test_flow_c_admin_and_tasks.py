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
            'tc_id': ['', ''],
            'tc_stdin': ["5", "9"],
            'tc_expected': ["25", "81"],
            'tc_hidden': ['0', '1'],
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
            'is_open': 'on',
            'status': 'published',
            'q_id': [''],
            'q_text': ["Binar qidiruv algoritmining vaqt murakkabligi nima?"],
            'q_a': ["O(log n)"],
            'q_b': ["O(n)"],
            'q_c': ["O(n^2)"],
            'q_d': ["O(1)"],
            'q_correct': ["A"],
            'q_expl': ["Binar qidiruv har bir qadamda qidiruv sohasini 2 marta qisqartiradi."],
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

    def test_lab_reference_function_blocks_hardcoded_cheat_solution(self):
        """
        O'qituvchi laboratoriya mashqiga to'g'ri funksiyani (sample_solution) va
        majburiy funksiya nomini (required_function_name) kiritganda:
        1) O'quvchi shunchaki print(javob) qilsa rad etiladi.
        2) O'quvchi funksiya yozib ichida faqat bitta javobni qattiq kodlasa (return 10),
           o'qituvchi funksiyasi va yashirin testlar buni ushlaydi va xato qaytaradi.
        3) O'quvchi to'g'ri funksiya ketma-ketligini yozgandagina 100% qabul qilinadi.
        """
        self.client_admin.post('/boshqaruv/laboratoriya/yangi/', {
            'title': "Ikki son ko'paytmasi funksiyasi",
            'slug': "kopaytma-funksiya",
            'language': self.lang.id,
            'section': self.section.id,
            'difficulty': 'easy',
            'task_format': 'code_writing',
            'xp_reward': 25,
            'description': "kopaytir(a, b) funksiyasini yozing.",
            'required_function_name': 'kopaytir',
            'forbidden_constructs': 'eval, exec',
            'sample_solution': "def kopaytir(a, b):\n    return a * b",
            'tc_id': ['', ''],
            'tc_stdin': ["3 4", "7 8"],
            'tc_expected': ["12", "56"],
            'tc_hidden': ['0', '1'],
            'status': 'published'
        })
        task = LabTask.objects.get(slug='kopaytma-funksiya')
        self.assertEqual(task.required_function_name, 'kopaytir')

        # 1-holat: O'quvchi funksiya yozmasdan shunchaki print(12) yozadi -> RAD ETILADI
        resp_cheat1 = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "print(12)", 'action': 'submit'},
            content_type='application/json'
        )
        data_cheat1 = resp_cheat1.json()
        self.assertFalse(data_cheat1['is_passed'])
        self.assertIn("kopaytir", data_cheat1['error_message'])

        # 2-holat: O'quvchi funksiya yozadi, lekin return o'rniga print() qiladi -> RAD ETILADI
        resp_cheat2 = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "def kopaytir(a, b):\n    print(a * b)", 'action': 'submit'},
            content_type='application/json'
        )
        data_cheat2 = resp_cheat2.json()
        self.assertFalse(data_cheat2['is_passed'])
        self.assertIn("return", data_cheat2['error_message'])

        # 3-holat: O'quvchi taqiqlangan eval() funksiyasidan foydalanadi -> RAD ETILADI
        resp_cheat3 = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "def kopaytir(a, b):\n    return eval('a * b')", 'action': 'submit'},
            content_type='application/json'
        )
        data_cheat3 = resp_cheat3.json()
        self.assertFalse(data_cheat3['is_passed'])
        self.assertIn("eval", data_cheat3['error_message'])

        # 4-holat: O'quvchi to'g'ri javob chiqaradigan xato/hardcoded funksiya yozadi (return 12) -> RAD ETILADI
        resp_cheat4 = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "def kopaytir(a, b):\n    return 12", 'action': 'submit'},
            content_type='application/json'
        )
        data_cheat4 = resp_cheat4.json()
        self.assertFalse(data_cheat4['is_passed'])

        # 5-holat: O'quvchi haqiqiy to'g'ri funksiyani yozadi -> QABUL QILINADI!
        resp_valid = self.client_student.post(
            f'/lab/{task.slug}/execute/',
            data={'code': "def kopaytir(x, y):\n    natija = x * y\n    return natija", 'action': 'submit'},
            content_type='application/json'
        )
        data_valid = resp_valid.json()
        self.assertTrue(data_valid['is_passed'])
        self.assertEqual(data_valid['status'], 'accepted')

    def test_multi_question_quiz_creation_and_teacher_preview_isolation(self):
        """
        1) O'qituvchi bitta vazifaga bir vaqtning o'zida bir nechta test savollarini qo'sha oladi.
        2) O'qituvchi (Admin) 'O'quvchi sinov rejimi'da test va laboratoriya ishlaganda,
           natijasi tekshiriladi, lekin XP, reyting va statistikaga yozilmaydi!
        """
        resp_create = self.client_admin.post('/boshqaruv/vazifalar/yangi/', {
            'title': "Ko'p Savolli Python Sinovi",
            'slug': "kop-savolli-sinov",
            'assignment_type': 'homework',
            'submission_format': 'quiz',
            'section': self.section.id,
            'description': "3 ta savoldan iborat test.",
            'xp_reward': 90,
            'is_open': 'on',
            'status': 'published',
            'q_id': ['', '', ''],
            'q_text': ["1-savol: 2 + 2 nechaga teng?", "2-savol: len('uz') nechaga teng?", "3-savol: 3 * 3 nechaga teng?"],
            'q_a': ["4", "1", "6"],
            'q_b': ["5", "2", "9"],
            'q_c': ["6", "3", "12"],
            'q_d': ["7", "4", "3"],
            'q_correct': ["A", "B", "B"],
            'q_expl': ["", "Uzunligi 2", "Ko'paytma 9"]
        })
        self.assertEqual(resp_create.status_code, 302)
        asg = Assignment.objects.get(slug='kop-savolli-sinov')
        self.assertEqual(asg.questions.count(), 3)

        # Admin O'quvchi sinov rejimiga kiradi va shu testni o'zi ishlab ko'radi
        resp_hub = self.client_admin.get('/boshqaruv/sinov-rejimi/')
        self.assertEqual(resp_hub.status_code, 200)
        self.assertContains(resp_hub, "Savolli Python Sinovi")

        initial_admin_xp = self.admin.xp
        initial_subs_count = AssignmentSubmission.objects.count()

        q_list = list(asg.questions.order_by('order', 'id'))
        resp_admin_solve = self.client_admin.post(
            f'/vazifa/{asg.slug}/bajarish/',
            data={'answers': {str(q_list[0].id): 'A', str(q_list[1].id): 'B', str(q_list[2].id): 'B'}},
            content_type='application/json'
        )
        self.assertEqual(resp_admin_solve.status_code, 200)
        solve_data = resp_admin_solve.json()
        self.assertTrue(solve_data['ok'])
        self.assertEqual(solve_data['score'], 100)
        self.assertTrue(solve_data['is_teacher_preview'])

        # Admin XP oshmagan va AssignmentSubmission bazaga yozilmagan bo'lishi SHART!
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.xp, initial_admin_xp)
        self.assertEqual(AssignmentSubmission.objects.count(), initial_subs_count)

    def test_student_registration_flow(self):
        """Mehmon foydalanuvchi /royxatdan-otish/ sahifasidan yangi talaba hisobini ocha oladi"""
        resp_get = self.client_guest.get('/royxatdan-otish/')
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, "Ro'yxatdan o'tish")

        resp_post = self.client_guest.post('/royxatdan-otish/', {
            'full_name': "Yangi Talaba Sardor",
            'phone': "+998905556677",
            'password': "SardorPassword123!",
            'confirm_password': "SardorPassword123!"
        })
        self.assertEqual(resp_post.status_code, 302)
        new_user = User.objects.filter(phone="+998905556677").first()
        self.assertIsNotNone(new_user)
        self.assertEqual(new_user.full_name, "Yangi Talaba Sardor")
        self.assertEqual(new_user.role, User.Role.STUDENT)
