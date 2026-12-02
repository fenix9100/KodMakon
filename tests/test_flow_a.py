from django.test import TestCase, Client
from apps.accounts.models import User
from apps.courses.models import Section, Book, Chapter, ContentStatus
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase

class TestFlowA(TestCase):
    """
    Ssenariy A:
    Admin yangi bo'lim (masalan, 'Java') yaratadi, kitob va bob qo'shadi,
    laboratoriya mashqini nashr qiladi.
    Talaba kabinetiga kirib shu bob va mashqni topadi.
    """
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser(
            phone="+998990000001",
            password="AdminPassword123!",
            full_name="Bosh Admin"
        )
        self.student = User.objects.create_user(
            phone="+998990000002",
            password="StudentPassword123!",
            full_name="Talaba Alisher"
        )

    def test_admin_creates_new_section_and_content_then_student_discovers_it(self):
        # 1. Admin creates new Section "Java Enterprise" without modifying code
        java_section = Section.objects.create(
            name="Java Enterprise",
            slug="java-enterprise",
            description="Universitet yangi o'quv dasturi",
            icon="bi-cup-hot",
            execution_language_hint="java"
        )
        self.assertEqual(java_section.slug, "java-enterprise")

        # 2. Admin adds Book
        java_book = Book.objects.create(
            section=java_section,
            title="Java Asoslari va OOP",
            slug="java-asoslari",
            description="Klasslar, interfeyslar va inkapsulyatsiya",
            is_public_free=True,
            status=ContentStatus.PUBLISHED
        )

        # 3. Admin adds Chapter
        java_chapter = Chapter.objects.create(
            book=java_book,
            title="Sinflar va Obyektlar",
            slug="1-sinflar-va-obyektlar",
            chapter_number=1,
            word_count=1450,
            content="Java dasturlash tilida sinflar ob'ektning qolipi hisoblanadi.",
            summary="class - sinf ta'rifi | new - obyekt yaratish",
            student_work="Car sinfini yarating va laboratoriyada topshiring.",
            status=ContentStatus.PUBLISHED
        )

        # 4. Admin configures Language & Lab Task
        java_lang, _ = LabLanguage.objects.get_or_create(
            code="java",
            defaults={"name": "Java 21", "status": LabLanguage.Status.COMING_SOON}
        )

        java_task = LabTask.objects.create(
            title="Java: Car sinfini yaratish",
            slug="java-car-class",
            language=java_lang,
            section=java_section,
            chapter=java_chapter,
            difficulty=LabTask.Difficulty.EASY,
            task_format=LabTask.Format.CODE_WRITING,
            xp_reward=15,
            description="Car sinfini e'lon qiling va unga brand maydoni bering.",
            starter_code="public class Car {\n    String brand;\n}",
            status=ContentStatus.PUBLISHED
        )

        TaskTestCase.objects.create(
            task=java_task,
            stdin="",
            expected_output="BMW",
            is_hidden=False
        )

        # 5. Talaba tizimga kiradi
        login_success = self.client.login(username="+998990000002", password="StudentPassword123!")
        self.assertTrue(login_success)

        # 6. Talaba kitoblar katalogida yangi "Java Enterprise" bo'limini va kitobni ko'radi
        resp_catalog = self.client.get('/')
        self.assertEqual(resp_catalog.status_code, 200)
        self.assertContains(resp_catalog, "Java Enterprise")
        self.assertContains(resp_catalog, "Java Asoslari va OOP")

        # 7. Talaba bob sahifasiga kiradi
        resp_chapter = self.client.get(f'/oqish/{java_book.slug}/{java_chapter.slug}/')
        self.assertEqual(resp_chapter.status_code, 200)
        self.assertContains(resp_chapter, "Sinflar va Obyektlar")
        self.assertContains(resp_chapter, "Car sinfini yaratish")

        # 8. Talaba laboratoriya sahifasida mashqni topadi
        resp_lab = self.client.get('/lab/?til=java')
        self.assertEqual(resp_lab.status_code, 200)
        self.assertContains(resp_lab, "Java: Car sinfini yaratish")

        # 10. Admin uy vazifasini qo'shadi (bo'sh bazaga demo ma'lumot avtomatik qo'shilmaydi),
        # talaba Uy vazifalari (/vazifa/) va Sinovlar (/sinov/) sahifalarini ochadi
        from apps.courses.models import Assignment
        Assignment.objects.create(slug='uv-01', title="1-uy vazifasi: Java OOP", description="Test",
                                  status=ContentStatus.PUBLISHED)
        resp_vazifa = self.client.get('/vazifa/')
        self.assertEqual(resp_vazifa.status_code, 200)
        self.assertContains(resp_vazifa, "Uy Vazifalari")
        self.assertContains(resp_vazifa, "1-uy vazifasi")

        resp_sinov = self.client.get('/sinov/')
        self.assertEqual(resp_sinov.status_code, 200)
        self.assertContains(resp_sinov, "Bilimingizni Tekshiring")
        self.assertContains(resp_sinov, "Oldingi sinovlar")

        # 11. Qidiruvda yangi Java bo'limi va teglar orqali topish
        resp_search = self.client.get('/qidiruv/?q=Java')
        self.assertEqual(resp_search.status_code, 200)
        self.assertContains(resp_search, "Java Asoslari va OOP")
