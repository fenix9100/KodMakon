"""
Go mashg'uloti tili, ijro muhiti va sandbox cheklovlari testi.
1. 'Go: Hello World' mashg'ulotining biriktirilgan tili Go (code='go') ekanligini tekshiradi.
2. Go ijro muhiti ulanmagan bo'lsa, mashqni Python yoki boshqa tilda bajarib 'Qabul qilindi' olish holatini bloklaydi.
3. API orqali yuborilganda 'runtime_unavailable' holati va o'zbekcha xabar qaytishini tasdiqlaydi.
4. C++, Java va Go xavfsizlik filtrlari (.env, db.sqlite3, socket, system/exec) bloklanishini tekshiradi.
"""
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from apps.courses.models import Section, Book, Chapter, ContentStatus
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.sandbox.runner import (
    execute_task_code, 
    run_go_code, 
    check_go_security, 
    check_cpp_security, 
    check_java_security,
    JobObjectSandbox
)

User = get_user_model()

class GoTaskAndSandboxStrictTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            phone='+998997778899',
            password='TestPassword123!',
            full_name='Test Foydalanuvchi'
        )

        # Go tili
        self.go_lang, _ = LabLanguage.objects.get_or_create(
            code='go',
            defaults={
                'name': 'Go (Golang)',
                'status': LabLanguage.Status.COMING_SOON,
                'editor_mode': 'go',
                'order': 6
            }
        )

        # Python tili
        self.py_lang, _ = LabLanguage.objects.get_or_create(
            code='python',
            defaults={
                'name': 'Python 3.13',
                'status': LabLanguage.Status.ACTIVE,
                'editor_mode': 'python',
                'order': 1
            }
        )

        self.section = Section.objects.create(
            name="Go Dasturlash Tili",
            slug="go-section-test",
            is_active=True
        )

        self.book = Book.objects.create(
            title="Go Asoslari",
            slug="go-book-test",
            section=self.section,
            status=ContentStatus.PUBLISHED
        )

        self.chapter = Chapter.objects.create(
            book=self.book,
            title="1-bob: Kirish",
            slug="1-bob-kirish-test",
            order=1,
            status=ContentStatus.PUBLISHED
        )

        # Go mashg'uloti aniq Go tiliga biriktirilgan
        self.go_task = LabTask.objects.create(
            title="Go: Hello World chop etish",
            slug="go-hello-world-test",
            language=self.go_lang,
            section=self.section,
            chapter=self.chapter,
            status=ContentStatus.PUBLISHED,
            starter_code='package main\n\nimport "fmt"\n\nfunc main() {\n    // Kod\n}',
            xp_reward=20
        )

        TaskTestCase.objects.create(
            task=self.go_task,
            expected_output="Salom Go!",
            order=1,
            is_hidden=False
        )

    def test_go_task_language_is_strictly_go(self):
        """Mashqning dasturlash tili 'go' ekanligini tasdiqlash"""
        self.assertEqual(self.go_task.language.code, 'go')
        self.assertNotEqual(self.go_task.language.code, 'python')

    def test_submitting_python_code_to_go_task_fails_and_not_accepted(self):
        """
        Go mashg'ulotiga Python kodi (print('Salom Go!')) yuborilganda,
        tizim uni Python sifatida qabul qilib 'accepted' (Qabul qilindi) qaytarmasligi kerak.
        """
        python_code = "print('Salom Go!')"
        res = execute_task_code(task=self.go_task, code=python_code, is_submit=True)

        # Natija hech qachon 'accepted' bo'lmasligi shart
        self.assertFalse(res['is_passed'])
        self.assertNotEqual(res['status'], 'accepted')
        # Agar Go muhiti o'rnatilmagan bo'lsa, 'runtime_unavailable' qaytishi kerak
        self.assertIn(res['status'], ['runtime_unavailable', 'compilation_error'])

    def test_go_runtime_unavailable_clear_uzbek_message(self):
        """Go ijro muhiti ulanmagan bo'lsa, tushunarli o'zbekcha xabar qaytishi kerak"""
        res = run_go_code("package main\nfunc main(){}")
        if res.status == 'runtime_unavailable':
            self.assertIn("Go dasturlash tili ijro muhiti", res.error_message)
            self.assertIn("serverda o'rnatilmagan", res.error_message)
            self.assertIn("boshqa tilda bajarish taqiqlangan", res.error_message)

    def test_api_execution_for_go_task_rejects_foreign_language(self):
        """API orqali Go mashg'ulotiga yechim topshirilganda baholash nazorati"""
        self.client.force_login(self.user)
        url = f"/lab/{self.go_task.slug}/execute/"

        response = self.client.post(
            url,
            data={'code': "print('Salom Go!')", 'action': 'submit'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['ok'])
        self.assertFalse(data['is_passed'])
        self.assertNotEqual(data['status'], 'accepted')
        self.assertIn(data['status'], ['runtime_unavailable', 'compilation_error'])

    def test_security_checkers_block_sensitive_access(self):
        """C++, Java va Go xavfsizlik filtrlari maxfiy fayllar va tizim chaqiriqlarini to'xtatishi kerak"""
        # C++ cheklovlari
        self.assertIsNotNone(check_cpp_security('#include <winsock2.h>'))
        self.assertIsNotNone(check_cpp_security('system("dir");'))
        self.assertIsNotNone(check_cpp_security('std::ifstream f(".env");'))
        self.assertIsNotNone(check_cpp_security('std::ifstream f("db.sqlite3");'))
        self.assertIsNone(check_cpp_security('#include <iostream>\nint main(){ std::cout << "OK"; }'))

        # Java cheklovlari
        self.assertIsNotNone(check_java_security('new java.net.Socket("example.com", 80);'))
        self.assertIsNotNone(check_java_security('Runtime.getRuntime().exec("notepad");'))
        self.assertIsNotNone(check_java_security('new FileReader(".env");'))
        self.assertIsNone(check_java_security('public class Solution { public static void main(String[] args){ System.out.println("OK"); } }'))

        # Go cheklovlari
        self.assertIsNotNone(check_go_security('import "net/http"'))
        self.assertIsNotNone(check_go_security('import "os/exec"'))
        self.assertIsNotNone(check_go_security('os.Open(".env")'))
        self.assertIsNone(check_go_security('package main\nimport "fmt"\nfunc main(){ fmt.Println("OK") }'))

    def test_job_object_sandbox_active_on_windows(self):
        """Windows OS da Job Object faolligi va resurs cheklovlari mavjudligi"""
        import os
        sandbox = JobObjectSandbox(memory_mb=128, max_processes=2)
        if os.name == 'nt':
            self.assertTrue(sandbox.is_active)
            self.assertIsNotNone(sandbox.handle)
        sandbox.close()
