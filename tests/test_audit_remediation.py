from django.test import TestCase, Client
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User, DailyActivity
from apps.courses.models import (
    Book, Chapter, Course, Section, ContentStatus,
    Assignment, AssignmentQuestion, AssignmentSubmission, SubmissionFormat, AssignmentType
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.results.models import Submission, UserTaskProgress, SubmissionStatus


class AuditRemediationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.student = User.objects.create_user(
            phone="+998901112233",
            password="StrongPassword123!",
            full_name="Remediation Tester",
            role=User.Role.STUDENT,
            xp=0
        )
        self.admin = User.objects.create_superuser(
            phone="+998909998877",
            password="AdminPassword123!",
            full_name="Admin Chief"
        )
        self.section = Section.objects.create(name="Dasturlash", slug="dasturlash")
        self.lang, _ = LabLanguage.objects.get_or_create(code="python", defaults={"name": "Python 3.13"})
        self.book = Book.objects.create(
            title="Python Asoslari",
            slug="python-asoslari",
            section=self.section,
            description="Boshlang'ich darslar",
            status=ContentStatus.PUBLISHED
        )
        self.chapter = Chapter.objects.create(
            book=self.book,
            title="1-bob: Kirish",
            slug="1-kirish",
            chapter_number=1,
            order=1,
            content="Python bu dasturlash tili.",
            status=ContentStatus.PUBLISHED
        )

    # 1. Open Redirect Protection
    def test_open_redirect_is_blocked(self):
        malicious_urls = [
            "https://attacker.com/malicious",
            "//attacker.com",
            "http://evil.com/phishing",
            "javascript:alert(1)"
        ]
        for bad_url in malicious_urls:
            resp = self.client.post(f'/kirish/?keyin={bad_url}', {
                'phone': "+998901112233",
                'password': "StrongPassword123!",
                'next': bad_url
            })
            self.assertEqual(resp.status_code, 302)
            # Must NOT redirect to malicious domain; must redirect to /kabinet/ or local safe path
            self.assertFalse(resp.url.startswith("http://evil.com"))
            self.assertFalse(resp.url.startswith("https://attacker.com"))
            self.assertFalse(resp.url.startswith("//attacker.com"))
            self.assertEqual(resp.url, "/kabinet/")
            self.client.logout()

    # 2. XP Farming Exploit Prevention
    def test_xp_farming_prevented_on_repeated_passing_submissions(self):
        asg = Assignment.objects.create(
            title="Sinov Test 1",
            slug="sinov-test-1",
            section=self.section,
            submission_format=SubmissionFormat.QUIZ,
            assignment_type=AssignmentType.HOMEWORK,
            xp_reward=50,
            status=ContentStatus.PUBLISHED
        )
        q = AssignmentQuestion.objects.create(
            assignment=asg,
            question_text="Python nima?",
            choice_a="Dasturlash tili",
            choice_b="Ilon turi",
            correct_choice="A",
            order=1
        )

        self.client.force_login(self.student)

        # 1-topshirish: to'g'ri javob -> 50 XP beriladi
        resp1 = self.client.post(f"/vazifa/{asg.slug}/bajarish/", {
            f"q_{q.id}": "A"
        })
        self.assertEqual(resp1.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.xp, 50)

        # 2-topshirish (qayta yuborish): XP qayta QO'SHILMASLIGI kerak!
        resp2 = self.client.post(f"/vazifa/{asg.slug}/bajarish/", {
            f"q_{q.id}": "A"
        })
        self.assertEqual(resp2.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.xp, 50, "XP qayta topshirilganda ko'paymasligi kerak!")

    # 3. Non-admin Access to Admin Stats returns 403 (No infinite 302 cycle)
    def test_student_gets_403_on_admin_stats(self):
        self.client.force_login(self.student)
        resp = self.client.get('/boshqaruv/statistika/')
        self.assertEqual(resp.status_code, 403)

    # 4. Admin Stats Parameter Sanitization (No 500 error on invalid inputs)
    def test_admin_stats_handles_fuzz_params_gracefully(self):
        self.client.force_login(self.admin)
        fuzz_params = [
            "?talaba=abc",
            "?kurs=undefined",
            "?sana_boshi=not-a-date&sana_oxiri=9999-99-99",
            "?talaba=-1",
            "?talaba=' OR 1=1 --",
            "?davr=invalid_filter"
        ]
        for query in fuzz_params:
            resp = self.client.get(f'/boshqaruv/statistika/{query}')
            self.assertEqual(resp.status_code, 200, f"Failed on query: {query}")

    # 5. File Upload Security for Avatar
    def test_avatar_upload_restricts_dangerous_file_types(self):
        self.client.force_login(self.student)

        # Malicious shell file
        evil_file = SimpleUploadedFile("shell.php", b"<?php phpinfo(); ?>", content_type="application/x-php")
        resp = self.client.post('/profil/', {
            'action': 'update_info',
            'full_name': "Hacker",
            'avatar': evil_file
        })
        self.assertEqual(resp.status_code, 302)
        self.student.refresh_from_db()
        self.assertFalse(self.student.avatar.name.endswith(".php"))

        # Valid image file
        good_file = SimpleUploadedFile("avatar.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", content_type="image/png")
        resp_good = self.client.post('/profil/', {
            'action': 'update_info',
            'full_name': "Tester Valid",
            'avatar': good_file
        })
        self.assertEqual(resp_good.status_code, 302)
        self.student.refresh_from_db()
        self.assertTrue(self.student.avatar.name.endswith(".png"))

    # 6. Password Confirmation Mismatch
    def test_password_change_requires_confirmation(self):
        self.client.force_login(self.student)
        resp = self.client.post('/profil/', {
            'action': 'change_password',
            'old_password': "StrongPassword123!",
            'new_password': "NewSecretPassword123!",
            'confirm_password': "DifferentMismatch123!"
        })
        self.assertEqual(resp.status_code, 302)
        # Parol o'zgarmasligi kerak
        self.assertTrue(self.student.check_password("StrongPassword123!"))
        self.assertFalse(self.student.check_password("NewSecretPassword123!"))

    # 7. Chapter Reading F5 Stats Inflation Prevention
    def test_chapter_read_f5_does_not_inflate_chapters_count(self):
        self.client.force_login(self.student)
        # 1-marta o'qish
        self.client.get(f"/oqish/{self.book.slug}/{self.chapter.slug}/")
        act = DailyActivity.objects.filter(user=self.student, date=timezone.now().date()).first()
        self.assertIsNotNone(act)
        initial_chapters = act.chapters_read

        # 2-marta o'qish (F5 refresh)
        self.client.get(f"/oqish/{self.book.slug}/{self.chapter.slug}/")
        act.refresh_from_db()
        self.assertEqual(act.chapters_read, initial_chapters, "F5 qilinganda o'qilgan boblar soni oshmasligi kerak!")

    # 8. Admin Book Duplicate Slug Protection
    def test_admin_book_create_duplicate_slug_does_not_500(self):
        self.client.force_login(self.admin)
        resp = self.client.post('/boshqaruv/kitoblar/yangi/', {
            'title': "Python Asoslari",
            'slug': "python-asoslari",  # Already exists!
            'section': self.section.id,
            'description': "Duplicate test",
            'status': 'published'
        })
        # Should NOT return 500 IntegrityError; should return 200 with error message
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "allaqachon mavjud")

    # 9. Cyrillic / Emoji Slug & Auto-Unique Slug Protection (#1)
    def test_cyrillic_title_transliterates_and_emoji_only_rejected(self):
        self.client.force_login(self.admin)
        # 1) Kirill sarlavha -> lotin slugga o'giriladi
        resp_cyr = self.client.post('/boshqaruv/kitoblar/yangi/', {
            'title': "Тест китоб ўзбекча",
            'slug': "",
            'section': self.section.id,
            'description': "Kirill testi",
            'status': 'published'
        })
        self.assertEqual(resp_cyr.status_code, 302)
        self.assertTrue(Book.objects.filter(slug='test-kitob-ozbekcha').exists())

        # 2) Xuddi shu nom bilan 2-marta bo'sh slug yuborilsa -> -2 qo'shiladi (500 bermaydi)
        resp_cyr2 = self.client.post('/boshqaruv/kitoblar/yangi/', {
            'title': "Тест китоб ўзбекча",
            'slug': "",
            'section': self.section.id,
            'description': "Kirill testi 2",
            'status': 'published'
        })
        self.assertEqual(resp_cyr2.status_code, 302)
        self.assertTrue(Book.objects.filter(slug='test-kitob-ozbekcha-2').exists())

        # 3) Faqat emoji sarlavha va bo'sh slug -> xato xabari qaytadi, bo'sh slug="" saqlanmaydi
        resp_emoji = self.client.post('/boshqaruv/kitoblar/yangi/', {
            'title': "🚀🔥",
            'slug': "",
            'section': self.section.id,
            'description': "Emoji test",
            'status': 'published'
        })
        self.assertEqual(resp_emoji.status_code, 200)
        self.assertFalse(Book.objects.filter(slug='').exists())
        self.assertContains(resp_emoji, "lotin harflarida kiriting")

    # 10. Integer Overflow & Negative XP Protection (#2)
    def test_large_or_negative_integer_does_not_500_overflow(self):
        self.client.force_login(self.admin)
        resp_huge = self.client.post('/boshqaruv/laboratoriya/yangi/', {
            'title': "Overflow Test",
            'slug': "overflow-test",
            'language': self.lang.id,
            'section': self.section.id,
            'xp_reward': "999999999999999999999",
            'description': "Katta son testi"
        })
        self.assertEqual(resp_huge.status_code, 200)
        self.assertContains(resp_huge, "oralig&#x27;ida")
        self.assertFalse(LabTask.objects.filter(slug='overflow-test').exists())

    # 11. Phone Format & Whitespace Password Validation (#3, #4)
    def test_registration_rejects_emoji_phone_and_whitespace_password(self):
        # Emoji phone
        resp_emoji_phone = self.client.post('/royxatdan-otish/', {
            'full_name': "Emoji User",
            'phone': "😀😀😀😀😀😀😀😀😀",
            'password': "ValidPassword123!",
            'confirm_password': "ValidPassword123!"
        })
        self.assertEqual(resp_emoji_phone.status_code, 200)
        self.assertFalse(User.objects.filter(full_name="Emoji User").exists())

        # Fake all-zero phone
        resp_zero_phone = self.client.post('/royxatdan-otish/', {
            'full_name': "Zero User",
            'phone': "+998000000000",
            'password': "ValidPassword123!",
            'confirm_password': "ValidPassword123!"
        })
        self.assertEqual(resp_zero_phone.status_code, 200)
        self.assertFalse(User.objects.filter(full_name="Zero User").exists())

        # Whitespace-only password
        resp_space_pass = self.client.post('/royxatdan-otish/', {
            'full_name': "Space User",
            'phone': "+998901234567",
            'password': "      ",
            'confirm_password': "      "
        })
        self.assertEqual(resp_space_pass.status_code, 200)
        self.assertFalse(User.objects.filter(phone="+998901234567").exists())

    # 12. Admin Delete Actions (#5) & GET Logout Protection (#6)
    def test_admin_delete_book_and_get_logout_blocked(self):
        self.client.force_login(self.admin)
        temp_book = Book.objects.create(
            title="O'chiriladigan Kitob",
            slug="ochiriladigan-kitob",
            section=self.section,
            status=ContentStatus.PUBLISHED
        )
        # GET delete should not be allowed (405)
        resp_get_del = self.client.get(f'/boshqaruv/kitoblar/{temp_book.slug}/ochirish/')
        self.assertEqual(resp_get_del.status_code, 405)
        self.assertTrue(Book.objects.filter(id=temp_book.id).exists())

        # POST delete succeeds
        resp_post_del = self.client.post(f'/boshqaruv/kitoblar/{temp_book.slug}/ochirish/')
        self.assertEqual(resp_post_del.status_code, 302)
        self.assertFalse(Book.objects.filter(id=temp_book.id).exists())

        # GET /chiqish/ does NOT log out the user
        resp_get_logout = self.client.get('/chiqish/')
        self.assertEqual(resp_get_logout.status_code, 302)
        resp_check = self.client.get('/boshqaruv/')
        self.assertEqual(resp_check.status_code, 200)  # Still logged in!

    # 13. Markdown Rendering (#7), Study Minutes & Teacher Isolation (#11, #12), Device Limit (#10)
    def test_markdown_study_minutes_teacher_isolation_and_device_limit(self):
        self.chapter.content = "### Sarlavha 1\n```python\nprint('Salom')\n```\n<script>alert('xss')</script>"
        self.chapter.save()

        # 1) Admin bobni o'qiganda progress va daqiqa yozilmaydi (#12)
        self.client.force_login(self.admin)
        resp_admin_read = self.client.get(f"/oqish/{self.book.slug}/{self.chapter.slug}/")
        self.assertEqual(resp_admin_read.status_code, 200)
        # Markdown rendered as <h3> and <pre><code...>, while <script> is stripped by nh3 (#7)
        self.assertContains(resp_admin_read, "<h3>Sarlavha 1</h3>")
        self.assertNotContains(resp_admin_read, "<script>alert")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.total_study_minutes, 0)

        # 2) Talaba bobni ochganda darhol tugatilgan bo'lib qolmaydi, faqat skroll (>=90%) va faol vaqt heartbeat orqali yoziladi
        self.client.force_login(self.student)
        self.client.get(f"/oqish/{self.book.slug}/{self.chapter.slug}/")
        from apps.courses.models import UserChapterProgress
        prog = UserChapterProgress.objects.get(user=self.student, chapter=self.chapter)
        self.assertFalse(prog.is_completed)

        import json
        for _ in range(2):
            UserChapterProgress.objects.filter(id=prog.id).update(
                last_read_at=timezone.now() - timezone.timedelta(seconds=35)
            )
            self.client.post(
                '/api/oqish-yurak-urishi/',
                data=json.dumps({
                    'item_type': 'chapter',
                    'item_id': self.chapter.id,
                    'delta_seconds': 30,
                    'scroll_percent': 95,
                    'video_percent': 0,
                }),
                content_type='application/json'
            )
        prog.refresh_from_db()
        self.student.refresh_from_db()
        self.assertTrue(prog.is_completed)
        self.assertEqual(self.student.total_study_minutes, 1)

        # 3) 2 ta qurilma limiti (#10): 3 ta alohida Client orqali kirilganda faqat 2 ta faol qurilma qoladi
        c1, c2, c3 = Client(), Client(), Client()
        c1.post('/kirish/', {'phone': "+998901112233", 'password': "StrongPassword123!"})
        c2.post('/kirish/', {'phone': "+998901112233", 'password': "StrongPassword123!"})
        c3.post('/kirish/', {'phone': "+998901112233", 'password': "StrongPassword123!"})
        from apps.accounts.models import UserDevice
        self.assertLessEqual(UserDevice.objects.filter(user=self.student).count(), 2)
