"""Nashr qilish tugmalari, onlayn terminal va C++/Java himoyasi uchun testlar."""
import json
import os
import tempfile

from django.core.cache import cache
from django.test import TestCase, Client, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Section, Book, Chapter, ContentStatus, Assignment
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.sandbox.grading import runtime_available, run_code
from apps.sandbox.runner import check_cpp_security, check_java_security, _cpp_user_part


class PublishButtonTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(phone='+998901112200', password='Admin12345', full_name='Admin')
        self.py = LabLanguage.objects.create(code='python', name='Python')
        self.client = Client()
        self.client.force_login(self.admin)
        self.task = LabTask.objects.create(title='Yig', slug='yig', language=self.py, description='a+b',
                                           sample_solution='a=int(input())\nb=int(input())\nprint(a+b)',
                                           status=ContentStatus.DRAFT)
        TaskTestCase.objects.create(task=self.task, stdin='4\n3', expected_output='7', is_hidden=False, order=1)

    def toggle(self, kind, pk, status):
        return self.client.post(reverse('admin_panel:toggle_status', args=[kind, pk]),
                                {'status': status, 'next': reverse('admin_panel:lab_list')})

    def test_list_shows_publish_button(self):
        resp = self.client.get(reverse('admin_panel:lab_list'))
        self.assertContains(resp, 'Nashr qilish')
        self.assertContains(resp, reverse('admin_panel:toggle_status', args=['lab', self.task.pk]))

    def test_publish_valid_lab_and_back_to_draft(self):
        resp = self.toggle('lab', self.task.pk, 'published')
        self.assertRedirects(resp, reverse('admin_panel:lab_list'), fetch_redirect_response=False)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, ContentStatus.PUBLISHED)
        self.toggle('lab', self.task.pk, 'draft')
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, ContentStatus.DRAFT)

    def test_broken_lab_is_not_published(self):
        self.task.test_cases.update(expected_output='8')
        self.toggle('lab', self.task.pk, 'published')
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, ContentStatus.DRAFT)

    def test_quiz_without_questions_not_published(self):
        asg = Assignment.objects.create(title='S', slug='s', description='d', submission_format='quiz',
                                        status=ContentStatus.DRAFT)
        self.toggle('assignment', asg.pk, 'published')
        asg.refresh_from_db()
        self.assertEqual(asg.status, ContentStatus.DRAFT)

    def test_book_and_chapter_toggle(self):
        sec = Section.objects.create(name='S', slug='s')
        book = Book.objects.create(title='K', slug='k', section=sec, status=ContentStatus.DRAFT)
        self.toggle('book', book.pk, 'published')
        book.refresh_from_db()
        self.assertEqual(book.status, ContentStatus.PUBLISHED)

    def test_form_publish_button(self):
        data = {'title': 'Yangi', 'slug': 'yangi', 'language': self.py.id, 'description': 'x',
                'task_format': 'code_writing', 'difficulty': 'easy', 'status': 'draft', 'xp_reward': 10,
                'sample_solution': 'print(int(input())*2)', 'tc_id': [''], 'tc_stdin': ['2'],
                'tc_expected': ['4'], 'tc_hidden': ['0'], 'action': 'publish'}
        self.client.post(reverse('admin_panel:lab_create'), data)
        self.assertEqual(LabTask.objects.get(slug='yangi').status, ContentStatus.PUBLISHED)

    def test_student_cannot_toggle(self):
        student = User.objects.create_user(phone='+998931112299', password='Talaba12345', full_name='T')
        c = Client()
        c.force_login(student)
        c.post(reverse('admin_panel:toggle_status', args=['lab', self.task.pk]), {'status': 'published'})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, ContentStatus.DRAFT)

    def test_unknown_kind_and_external_redirect(self):
        resp = self.client.post(reverse('admin_panel:toggle_status', args=['user', 1]), {'status': 'published'})
        self.assertEqual(resp.status_code, 302)
        resp = self.client.post(reverse('admin_panel:toggle_status', args=['lab', self.task.pk]),
                                {'status': 'draft', 'next': 'https://evil.example.com/'})
        self.assertNotIn('evil.example.com', resp['Location'])


class TerminalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(phone='+998931112288', password='Talaba12345', full_name='Ali')
        self.client = Client()

    def run_api(self, **body):
        return self.client.post(reverse('sandbox:terminal_run'), json.dumps(body), content_type='application/json')

    def test_requires_login(self):
        resp = self.client.get(reverse('sandbox:terminal'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.run_api(language='python', code='print(1)').status_code, 302)

    def test_page_and_python_run_with_stdin(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('sandbox:terminal')), 'termLanguages')
        data = self.run_api(language='python', code='print(int(input())*3)', stdin='5').json()
        self.assertTrue(data['ok'])
        self.assertEqual((data['status'], data['stdout']), ('accepted', '15'))

    def test_sandbox_still_applies(self):
        self.client.force_login(self.user)
        fd, victim = tempfile.mkstemp(prefix='pysphere_term_')
        os.close(fd)
        try:
            data = self.run_api(language='python', code=f"import os\nos.remove({victim!r})").json()
            self.assertNotEqual(data['status'], 'accepted')
            self.assertTrue(os.path.exists(victim))
        finally:
            os.remove(victim)

    def test_sql_returns_table(self):
        self.client.force_login(self.user)
        data = self.run_api(language='sql', code='SELECT 1 AS a, 2 AS b').json()
        self.assertEqual(data['columns'], ['a', 'b'])
        self.assertEqual(data['rows'], [['1', '2']])

    def test_validation_and_throttle(self):
        self.client.force_login(self.user)
        self.assertEqual(self.run_api(language='brainfuck', code='+').status_code, 400)
        self.assertEqual(self.run_api(language='python', code='   ').status_code, 400)
        self.assertEqual(self.client.post(reverse('sandbox:terminal_run'), 'xx', content_type='application/json').status_code, 400)
        with override_settings(CODE_RUN_RATE_LIMIT=2):
            cache.clear()
            self.run_api(language='python', code='print(1)')
            self.run_api(language='python', code='print(1)')
            self.assertEqual(self.run_api(language='python', code='print(1)').status_code, 429)


class NativeGuardTests(TestCase):
    """Kompilyatorsiz ham ishlaydigan statik tekshiruvlar."""

    def test_cpp_blocks_file_and_process_apis(self):
        bad = [
            '#include <cstdio>\nint main(){ fopen("db." "sqlite3", "w"); }',
            '#include <fstream>\nint main(){}',
            '#include "../../.env"\nint main(){}',
            '#define F "x.h"\n#include F\nint main(){}',
            '#line 1 "foo.h"\nint main(){ system("dir"); }',
            '#include <cstdio>\nint main(){ remove("a.txt"); }',
            'int main(){ asm("nop"); }',
        ]
        for code in bad:
            self.assertIsNotNone(check_cpp_security(code), code)

    def test_cpp_allows_normal_code(self):
        ok = ('#include <bits/stdc++.h>\nusing namespace std;\nint main(){ vector<int> v{1,2,2};'
              ' v.erase(remove(v.begin(), v.end(), 2), v.end()); string s = "fopen"; cout << v.size(); }')
        self.assertIsNone(check_cpp_security(ok))

    def test_cpp_macro_obfuscation_caught_after_preprocessing(self):
        pp = '# 1 "solution.cpp"\nint main(){ fopen("x","w"); }\n# 1 "C:/x/stdio.h" 1\nFILE* fopen(const char*);\n'
        self.assertIn('fopen', _cpp_user_part(pp, 'solution.cpp'))
        self.assertNotIn('const char', _cpp_user_part(pp, 'solution.cpp'))

    def test_java_guard(self):
        head = 'import java.util.*;\npublic class Solution { public static void main(String[] a) {'
        self.assertIsNone(check_java_security(head + 'System.out.println(new Scanner(System.in).nextInt()); }}'))
        self.assertIsNone(check_java_security('import java.io.*;\n' + head + '}}'))
        for body in ('java.nio.file.Files.delete(null);', 'R\\u0075ntime.getRuntime();',
                     'new java.io.FileWriter("x");', 'Runtime.getRuntime().exec("x");',
                     'Class.forName("x");', 'new java . net . Socket("a", 1);'):
            self.assertIsNotNone(check_java_security(head + body + '}}'), body)

    @override_settings(SANDBOX_ALLOW_NATIVE=False)
    def test_native_disabled_by_setting(self):
        self.assertFalse(runtime_available('cpp'))
        self.assertEqual(run_code('java', 'public class Solution{}').status, 'runtime_unavailable')
