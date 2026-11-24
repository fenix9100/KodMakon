from django.test import TestCase, Client
from apps.accounts.models import User
from apps.courses.models import Section
from apps.laboratory.models import LabLanguage, LabTask
from apps.results.models import Submission, UserTaskProgress, SubmissionStatus

class TestAdminStatsAndIsolation(TestCase):
    """
    1. Umumiy hisobotda bitta mashqni 3 marta topshirgan talaba uchun:
       3 ta urinish (total_attempts=3) va 1 ta bajarilgan mashq (solved_exercises=1).
    2. Server-side isolation: Talaba Boshqa talabaning shaxsiy natijalarini ko'ra olmasligi.
    """
    def setUp(self):
        self.client_student1 = Client()
        self.client_student2 = Client()
        self.client_admin = Client()

        self.student1 = User.objects.create_user(
            phone="+998993331111", password="Pass123!", full_name="Talaba Bir"
        )
        self.student2 = User.objects.create_user(
            phone="+998993332222", password="Pass123!", full_name="Talaba Ikki"
        )
        self.admin = User.objects.create_superuser(
            phone="+998993339999", password="Pass123!", full_name="Admin Nazorat"
        )

        self.lang, _ = LabLanguage.objects.get_or_create(code="python", defaults={"name": "Python 3.13"})
        self.section = Section.objects.create(name="Algoritmlar", slug="algoritmlar")
        self.task = LabTask.objects.create(
            title="Massiv yig'indisi",
            slug="massiv-yigindisi",
            language=self.lang,
            section=self.section,
            xp_reward=10
        )

    def test_three_submissions_count_as_three_attempts_and_one_solved_exercise(self):
        """
        Talaba 1 ta mashqni 3 marta topshirganda:
        - 1-urinish: xato (wrong_answer)
        - 2-urinish: xato (runtime_error)
        - 3-urinish: to'g'ri (accepted)
        Umumiy hisobotda: Jami urinishlar = 3, Yechilgan mashqlar = 1 bo'lishi shart.
        """
        # 0-urinish: Sinov tariqasida Yuritish (Run - is_run_only=True)
        Submission.objects.create(
            user=self.student1, task=self.task, code="print('test run')", status=SubmissionStatus.ACCEPTED, is_passed=True, is_run_only=True
        )

        # 1-urinish (Submit)
        sub1 = Submission.objects.create(
            user=self.student1, task=self.task, code="print('fail')", status=SubmissionStatus.WRONG_ANSWER, is_passed=False
        )
        prog, _ = UserTaskProgress.objects.get_or_create(user=self.student1, task=self.task)
        prog.attempts_count += 1
        prog.last_submission = sub1
        prog.save()

        # 2-urinish
        sub2 = Submission.objects.create(
            user=self.student1, task=self.task, code="error", status=SubmissionStatus.RUNTIME_ERROR, is_passed=False
        )
        prog.attempts_count += 1
        prog.last_submission = sub2
        prog.save()

        # 3-urinish
        sub3 = Submission.objects.create(
            user=self.student1, task=self.task, code="correct", status=SubmissionStatus.ACCEPTED, is_passed=True
        )
        prog.attempts_count += 1
        prog.is_solved = True
        prog.last_submission = sub3
        prog.save()

        # Tekshiruv: Talaba progress modeli
        self.assertEqual(prog.attempts_count, 3)
        self.assertTrue(prog.is_solved)

        # Tekshiruv: Admin statistikasi ko'rinishi
        self.client_admin.login(username="+998993339999", password="Pass123!")
        resp = self.client_admin.get(f'/boshqaruv/statistika/?talaba={self.student1.id}')
        self.assertEqual(resp.status_code, 200)

        # Contextdagi metrikalarni tekshirish
        total_attempts = resp.context['total_attempts_count']
        total_runs = resp.context['total_run_count']
        total_solved = resp.context['total_solved_count']

        self.assertEqual(total_attempts, 3, "Jami Submit urinishlar soni 3 ta bo'lishi kerak")
        self.assertEqual(total_runs, 1, "Jami Run (yuritish) urinishlar soni 1 ta bo'lishi kerak")
        self.assertEqual(total_solved, 1, "Yechilgan mashqlar soni 1 ta bo'lishi kerak")

    def test_student_cannot_access_other_student_submissions(self):
        """
        Boshqa talabaning natijalariga kirish huquqi server tomonida cheklanishini tekshirish.
        """
        # Student 1 topshiriq yuboradi
        sub1 = Submission.objects.create(
            user=self.student1, task=self.task, code="kod1", status=SubmissionStatus.ACCEPTED, is_passed=True
        )

        # Student 2 tizimga kiradi
        self.client_student2.login(username="+998993332222", password="Pass123!")

        # Student 2 shaxsiy natijalar sahifasiga kirganda Student 1 ning kodi ko'rinmasligi kerak
        resp = self.client_student2.get('/natijalarim/')
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "kod1")
        self.assertEqual(resp.context['total_attempts'], 0)

        # Student 2 admin statistikasiga kirishga uringanda kirish rad etilishi kerak (redirect yoki 403)
        resp_admin = self.client_student2.get('/boshqaruv/statistika/')
        # @user_passes_test redirects to login URL
        self.assertEqual(resp_admin.status_code, 302)
