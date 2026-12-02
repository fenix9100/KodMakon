import json
from django.test import TestCase, Client
from apps.accounts.models import User
from apps.courses.models import Section
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.results.models import Submission, UserTaskProgress
from apps.sandbox.runner import run_python_code, run_sql_query, run_cpp_code, compare_sql_results

class TestFlowBAndSandbox(TestCase):
    """
    Ssenariy B va Sandbox Testlari:
    - Python to'g'ri, xato, runtime xato va vaqt limiti (timeout) holatlari.
    - SQL so'rovi to'g'ri, xato, jadval chiqishi va ORDER BY tekshiruvi.
    - C++ ijro holati.
    - Talaba tarixida va admin statistikasida natijalar mos chiqishi.
    """
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser(
            phone="+998997770001",
            password="AdminPassword123!",
            full_name="Bosh Nazoratchi"
        )
        self.student = User.objects.create_user(
            phone="+998997770002",
            password="StudentPassword123!",
            full_name="Bahodir Talaba"
        )

        # Languages
        self.py_lang, _ = LabLanguage.objects.get_or_create(code="python", defaults={"name": "Python 3.13"})
        self.sql_lang, _ = LabLanguage.objects.get_or_create(code="sql", defaults={"name": "SQL"})
        self.cpp_lang, _ = LabLanguage.objects.get_or_create(code="cpp", defaults={"name": "C++ 17"})

        # Python Task (Begin22)
        self.py_task = LabTask.objects.create(
            title="Begin22: Qiymatlarni almashtirish",
            slug="begin22-test",
            language=self.py_lang,
            xp_reward=10,
            description="A va B ni almashtiring."
        )
        TaskTestCase.objects.create(task=self.py_task, stdin="3\n7", expected_output="7 3", is_hidden=False)
        TaskTestCase.objects.create(task=self.py_task, stdin="10\n-2", expected_output="-2 10", is_hidden=True)

        # SQL Task
        self.sql_task = LabTask.objects.create(
            title="SQL: Toshkentlik talabalar",
            slug="sql-toshkent-test",
            language=self.sql_lang,
            xp_reward=10,
            description="Tashkent shahridagi talabalarni student_id bo'yicha o'sish tartibida chiqaring.",
            sql_check_order=True
        )
        TaskTestCase.objects.create(
            task=self.sql_task,
            stdin="",
            expected_output="Madina Rahimova\nRustam Toshev\nAziza Saidova\nAziza Karimova\nZulfiya Karimova",
            is_hidden=False
        )

    # 1. PYTHON SANDBOX TESTS
    def test_python_correct_solution(self):
        code = "a = int(input())\nb = int(input())\nprint(f'{b} {a}')"
        res = run_python_code(code, stdin_data="3\n7")
        self.assertEqual(res.status, "accepted")
        self.assertEqual(res.stdout, "7 3")

    def test_python_wrong_answer(self):
        code = "a = int(input())\nb = int(input())\nprint(f'{a} {b}')"
        res = run_python_code(code, stdin_data="3\n7")
        self.assertEqual(res.status, "accepted")
        self.assertNotEqual(res.stdout, "7 3")

    def test_python_runtime_error(self):
        code = "a = int(input())\nprint(10 / 0)"
        res = run_python_code(code, stdin_data="3")
        self.assertEqual(res.status, "runtime_error")
        self.assertIn("ZeroDivisionError", res.stderr)

    def test_python_time_limit_exceeded(self):
        code = "import time\ntime.sleep(5)"
        # 1 soniyalik timeout bilan sinash
        res = run_python_code(code, stdin_data="", timeout_seconds=1)
        self.assertEqual(res.status, "time_limit_exceeded")
        self.assertIn("vaqt chegarasidan oshdi", res.error_message)

    # 2. SQL SANDBOX TESTS
    def test_sql_correct_query(self):
        query = "SELECT first_name, last_name FROM students WHERE city = 'Tashkent' ORDER BY student_id ASC;"
        res = run_sql_query(query)
        self.assertEqual(res.status, "accepted")
        self.assertEqual(res.table_columns, ["first_name", "last_name"])
        self.assertEqual(len(res.table_rows), 5)
        self.assertEqual(res.table_rows[0], ["Madina", "Rahimova"])

        # Check compare_sql_results with order
        expected = "Madina Rahimova\nRustam Toshev\nAziza Saidova\nAziza Karimova\nZulfiya Karimova"
        is_match = compare_sql_results(res.table_columns, res.table_rows, expected, check_order=True)
        self.assertTrue(is_match)

    def test_sql_syntax_error(self):
        query = "SELECT non_existing_col FROM unknown_table;"
        res = run_sql_query(query)
        self.assertEqual(res.status, "runtime_error")
        self.assertIn("SQL Sintaksis yoki bajarilish xatosi", res.error_message)

    # 3. C++ SANDBOX TEST
    def test_cpp_runner_checks_environment_properly(self):
        code = "#include <iostream>\nusing namespace std;\nint main() { cout << 42 << endl; return 0; }"
        res = run_cpp_code(code)
        # Res status must be either 'accepted' (if g++ is present) or 'runtime_unavailable' (if not installed)
        self.assertIn(res.status, ['accepted', 'runtime_unavailable'])
        if res.status == 'runtime_unavailable':
            # C++ standart holatda o'chirilgan (SANDBOX_ALLOW_NATIVE=False) yoki kompilyator yo'q
            self.assertTrue("C++" in res.error_message)

    # 4. END-TO-END FLOW B: Student Submits & Checks Results History and Admin Stats
    def test_flow_b_student_submits_and_verifies_history_and_admin_stats(self):
        self.client.login(username="+998997770002", password="StudentPassword123!")

        # 1. Student submits WRONG Python solution
        wrong_code = "a = input()\nb = input()\nprint('not correct')"
        resp_wrong = self.client.post(
            f'/lab/{self.py_task.slug}/execute/',
            data=json.dumps({'code': wrong_code, 'action': 'submit'}),
            content_type='application/json'
        )
        self.assertEqual(resp_wrong.status_code, 200)
        data_wrong = resp_wrong.json()
        self.assertFalse(data_wrong['is_passed'])
        self.assertEqual(data_wrong['status'], 'wrong_answer')

        # 2. Student submits TIMEOUT Python solution
        timeout_code = "import time\ntime.sleep(10)"
        resp_to = self.client.post(
            f'/lab/{self.py_task.slug}/execute/',
            data=json.dumps({'code': timeout_code, 'action': 'submit'}),
            content_type='application/json'
        )
        self.assertEqual(resp_to.status_code, 200)
        data_to = resp_to.json()
        self.assertFalse(data_to['is_passed'])
        self.assertEqual(data_to['status'], 'time_limit_exceeded')

        # 3. Student submits CORRECT Python solution
        correct_code = "a = int(input())\nb = int(input())\nprint(f'{b} {a}')"
        resp_correct = self.client.post(
            f'/lab/{self.py_task.slug}/execute/',
            data=json.dumps({'code': correct_code, 'action': 'submit'}),
            content_type='application/json'
        )
        self.assertEqual(resp_correct.status_code, 200)
        data_correct = resp_correct.json()
        self.assertTrue(data_correct['is_passed'])
        self.assertEqual(data_correct['status'], 'accepted')

        # 4. Check Student History
        resp_history = self.client.get('/natijalarim/')
        self.assertEqual(resp_history.status_code, 200)
        self.assertContains(resp_history, "Begin22: Qiymatlarni almashtirish")
        self.assertContains(resp_history, "Qabul qilindi")

        # 5. Check Admin Stats
        self.client.logout()
        self.client.login(username="+998997770001", password="AdminPassword123!")
        resp_admin = self.client.get(f'/boshqaruv/statistika/?talaba={self.student.id}')
        self.assertEqual(resp_admin.status_code, 200)
        self.assertContains(resp_admin, "Bahodir Talaba")
        self.assertContains(resp_admin, "Begin22: Qiymatlarni almashtirish")
        # 3 submissions on this task -> 3 attempts, 1 solved
        self.assertContains(resp_admin, "Bajarilgan")
