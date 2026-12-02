import json
from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import User
from apps.courses.models import (
    Section, Book, Chapter, Material, MaterialType,
    LearningPath, LearningPathStep, UserChapterProgress, UserMaterialProgress,
    Assignment, AssignmentType, SubmissionFormat, ContentStatus
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase


class MaterialsPathsAndLocksTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            phone='+998990001122',
            password='AdminPassword123!',
            full_name='Admin Ustoz',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.student = User.objects.create_user(
            phone='+998901112233',
            password='StudentPassword123!',
            full_name='Sinov Talaba',
            role=User.Role.STUDENT,
        )
        self.lang = LabLanguage.objects.create(
            name='Python', code='python', status=LabLanguage.Status.ACTIVE, order=1
        )
        self.section = Section.objects.create(
            name='Python Dasturlash', slug='python-dasturlash', execution_language_hint='python'
        )
        self.book = Book.objects.create(
            section=self.section,
            language=self.lang,
            title='Python Asoslari Kitobi',
            slug='python-asoslari-kitobi',
            description='Test kitob',
            status=ContentStatus.PUBLISHED,
        )
        self.chapter = Chapter.objects.create(
            book=self.book,
            title='Kirish bobi',
            slug='kirish-bobi',
            chapter_number=1,
            order=1,
            content='# Salom Python',
            status=ContentStatus.PUBLISHED,
        )

    def test_1_material_upload_file_type_validation(self):
        """2-ISH: Material yuklashda ruxsat etilmagan fayl turi (.exe/.php yoki mos bo'lmagan kengaytma) rad etilishi kerak."""
        self.client.force_login(self.admin)
        url = reverse('admin_panel:material_create', kwargs={'book_slug': self.book.slug})

        # 1) PDF turiga .exe fayl yuklashga urinish
        bad_file = SimpleUploadedFile("virus.exe", b"MZ fake binary", content_type="application/octet-stream")
        resp = self.client.post(url, {
            'title': 'Xavfli fayl',
            'material_type': MaterialType.PDF,
            'order': 1,
            'status': ContentStatus.PUBLISHED,
            'file': bad_file,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Material.objects.filter(title='Xavfli fayl').exists())

        # 2) To'g'ri .pdf fayl yuklash
        good_pdf = SimpleUploadedFile("qollanma.pdf", b"%PDF-1.4 fake pdf content", content_type="application/pdf")
        resp_ok = self.client.post(url, {
            'title': 'Rasmiy PDF Qollanma',
            'material_type': MaterialType.PDF,
            'order': 1,
            'status': ContentStatus.PUBLISHED,
            'file': good_pdf,
        })
        self.assertEqual(resp_ok.status_code, 302)
        mat = Material.objects.filter(title='Rasmiy PDF Qollanma').first()
        self.assertIsNotNone(mat)
        self.assertEqual(mat.material_type, MaterialType.PDF)

    def test_2_reading_heartbeat_validation_and_completion(self):
        """3-ISH: Skroll foizi validatsiyasi (soxta >100 yoki <0 rad etilishi) va >=90% da avtomatik tugatilishi."""
        mat = Material.objects.create(
            book=self.book,
            title='Maruza matni',
            slug='maruza-matni',
            material_type=MaterialType.TEXT,
            text_content='Uzun maruza matni...',
            order=1,
            status=ContentStatus.PUBLISHED,
        )
        self.client.force_login(self.student)
        hb_url = reverse('courses:reading_heartbeat_api')

        # 1) Soxta foiz (150%) -> HTTP 400
        bad_resp = self.client.post(
            hb_url,
            data=json.dumps({
                'item_type': 'material',
                'item_id': mat.id,
                'delta_seconds': 10,
                'scroll_percent': 150,
                'video_percent': 0,
            }),
            content_type='application/json'
        )
        self.assertEqual(bad_resp.status_code, 400)

        # 2) Manfiy foiz (-5%) -> HTTP 400
        neg_resp = self.client.post(
            hb_url,
            data=json.dumps({
                'item_type': 'material',
                'item_id': mat.id,
                'delta_seconds': 10,
                'scroll_percent': -5,
                'video_percent': 0,
            }),
            content_type='application/json'
        )
        self.assertEqual(neg_resp.status_code, 400)

        # 3) Haqiqiy heartbeat (50%, 15 soniya) -> is_completed=False
        ok_resp1 = self.client.post(
            hb_url,
            data=json.dumps({
                'item_type': 'material',
                'item_id': mat.id,
                'delta_seconds': 15,
                'scroll_percent': 50,
                'video_percent': 0,
            }),
            content_type='application/json'
        )
        self.assertEqual(ok_resp1.status_code, 200)
        prog = UserMaterialProgress.objects.get(user=self.student, material=mat)
        self.assertEqual(prog.max_scroll_percent, 50)
        self.assertFalse(prog.is_completed)

        # 4) 95% skroll yuborilganda -> is_completed=True, keyin 30% yuborilsa ham max_scroll_percent 95% qoladi
        ok_resp2 = self.client.post(
            hb_url,
            data=json.dumps({
                'item_type': 'material',
                'item_id': mat.id,
                'delta_seconds': 12,
                'scroll_percent': 95,
                'video_percent': 0,
            }),
            content_type='application/json'
        )
        self.assertEqual(ok_resp2.status_code, 200)
        prog.refresh_from_db()
        self.assertEqual(prog.max_scroll_percent, 95)
        self.assertTrue(prog.is_completed)
        self.assertIsNotNone(prog.completed_at)

        # Kamroq foiz (30%) yuborilganda 95% pasayib ketmasligi kerak
        self.client.post(
            hb_url,
            data=json.dumps({
                'item_type': 'material',
                'item_id': mat.id,
                'delta_seconds': 5,
                'scroll_percent': 30,
                'video_percent': 0,
            }),
            content_type='application/json'
        )
        prog.refresh_from_db()
        self.assertEqual(prog.max_scroll_percent, 95)

    def test_3_locked_lab_and_assignment_direct_url_protection(self):
        """4-ISH & 5-ISH: Kitob yoki O'quv yo'li tugatilmasdan turib /lab/<slug>/ va /vazifa/<slug>/ ga kirish HTTP 403 berishi."""
        lab = LabTask.objects.create(
            language=self.lang,
            section=self.section,
            book=self.book,
            title='Kitobga biriktirilgan Lab',
            slug='kitobga-biriktirilgan-lab',
            description='Kitob tugagach ochiladigan lab',
            xp_reward=20,
            status=ContentStatus.PUBLISHED,
        )
        asg = Assignment.objects.create(
            title='Kitobga biriktirilgan Vazifa',
            slug='kitobga-biriktirilgan-vazifa',
            assignment_type=AssignmentType.HOMEWORK,
            submission_format=SubmissionFormat.CODE,
            book=self.book,
            language=self.lang,
            description='Kitob tugagach ochiladigan vazifa',
            status=ContentStatus.PUBLISHED,
        )

        # 1) Talaba hali kitob bobini tugatmagan -> /lab/<slug>/ va /lab/<slug>/execute/ 403 qaytaradi
        self.client.force_login(self.student)
        lab_url = reverse('laboratory:detail', kwargs={'slug': lab.slug})
        lab_exec_url = reverse('laboratory:execute', kwargs={'slug': lab.slug})
        asg_url = reverse('courses:assignment_detail', kwargs={'slug': asg.slug})

        self.assertEqual(self.client.get(lab_url).status_code, 403)
        self.assertEqual(
            self.client.post(lab_exec_url, data=json.dumps({'code': 'print(1)', 'action': 'run'}), content_type='application/json').status_code,
            403
        )
        self.assertEqual(self.client.get(asg_url).status_code, 403)

        # 2) Admin uchun hech qachon qulflanmaydi -> HTTP 200
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(lab_url).status_code, 200)
        self.assertEqual(self.client.get(asg_url).status_code, 200)

        # 3) Talaba kitobdagi bobni tugatadi -> Lab va Vazifa ochiladi (HTTP 200)
        UserChapterProgress.objects.create(
            user=self.student,
            chapter=self.chapter,
            is_completed=True,
            max_scroll_percent=100,
        )
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(lab_url).status_code, 200)
        self.assertEqual(self.client.get(asg_url).status_code, 200)

    def test_4_learning_path_step_locking_and_progress(self):
        """5-ISH: O'quv yo'lida majburiy material tugatilmaguncha laboratoriya qadami qulflanishi va progress hisoblanishi."""
        mat = Material.objects.create(
            book=self.book,
            title='Yo\'l Materiali',
            slug='yol-materiali',
            material_type=MaterialType.TEXT,
            text_content='Matn',
            order=1,
            status=ContentStatus.PUBLISHED,
        )
        path_lab = LabTask.objects.create(
            language=self.lang,
            section=self.section,
            title='Yo\'l Laboratoriyasi',
            slug='yol-laboratoriyasi',
            description='Faqat yo\'lga biriktirilgan lab',
            xp_reward=25,
            status=ContentStatus.PUBLISHED,
        )
        path = LearningPath.objects.create(
            title='Python Full Yo\'l',
            slug='python-full-yol',
            description='To\'liq o\'quv yo\'li',
            language=self.lang,
            section=self.section,
            status=ContentStatus.PUBLISHED,
            enforce_sequential=False,
        )
        LearningPathStep.objects.create(
            path=path,
            step_type=LearningPathStep.StepType.MATERIAL,
            material=mat,
            is_required=True,
            order=1,
        )
        LearningPathStep.objects.create(
            path=path,
            step_type=LearningPathStep.StepType.LAB,
            lab_task=path_lab,
            is_required=True,
            order=2,
        )

        self.client.force_login(self.student)
        # Material tugatilmagan -> path_lab qulflangan (403)
        lab_url = reverse('laboratory:detail', kwargs={'slug': path_lab.slug})
        self.assertEqual(self.client.get(lab_url).status_code, 403)

        # Material tugatilgach -> path_lab ochiladi (200) va /yollar/ da 50% ko'rinadi
        UserMaterialProgress.objects.create(
            user=self.student,
            material=mat,
            is_completed=True,
            max_scroll_percent=100,
        )
        self.assertEqual(self.client.get(lab_url).status_code, 200)
        paths_resp = self.client.get(reverse('courses:paths'))
        self.assertEqual(paths_resp.status_code, 200)
        self.assertContains(paths_resp, '50%')
