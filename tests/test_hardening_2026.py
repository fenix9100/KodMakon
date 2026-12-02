"""
Audit tuzatishlari uchun regressiya testlari:
sandbox xavfsizligi, baholash formatlari, XP/reyting, vazifa cheklovlari, admin kiritish, login cheklovi.
"""
import json
import os
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, XPEvent
from apps.courses.models import (
    Section, Book, Chapter, ContentStatus, Assignment, AssignmentQuestion, AssignmentSubmission,
    AssignmentTestCase, AssignmentStart, AssignmentType, SubmissionFormat, ChapterExerciseAnswer,
)
from apps.laboratory.models import LabLanguage, LabTask, TaskTestCase
from apps.results.models import UserTaskProgress
from apps.sandbox.runner import run_python_code, run_sql_query
from apps.sandbox.grading import grade_against_tests, TestSpec


class SandboxHardeningTests(TestCase):
    def test_cannot_delete_or_list_files_outside_sandbox(self):
        fd, victim = tempfile.mkstemp(prefix='pysphere_victim_')
        os.close(fd)
        try:
            res = run_python_code(f"import os\nos.remove({victim!r})\nprint('REMOVED')")
            self.assertNotEqual(res.status, 'accepted')
            self.assertTrue(os.path.exists(victim))
            res = run_python_code("import os\nprint(os.listdir('/'))")
            self.assertNotEqual(res.status, 'accepted')
        finally:
            os.remove(victim)

    def test_ctypes_and_process_creation_blocked(self):
        self.assertNotEqual(run_python_code("import ctypes").status, 'accepted')
        self.assertNotEqual(run_python_code("import subprocess").status, 'accepted')
        self.assertNotEqual(run_python_code("import os\nos.system('echo hi')").status, 'accepted')

    def test_cannot_write_into_interpreter_directories(self):
        import sys
        target = os.path.join(sys.base_prefix, 'pysphere_pwn.txt')
        res = run_python_code(f"open({target!r}, 'w').write('x')")
        self.assertNotEqual(res.status, 'accepted')
        self.assertFalse(os.path.exists(target))

    def test_normal_programs_still_work(self):
        res = run_python_code("import json, math, collections\nopen('a.txt','w').write('ok')\nprint(open('a.txt').read(), math.isqrt(16))")
        self.assertEqual(res.status, 'accepted', res.stderr)
        self.assertEqual(res.stdout, 'ok 4')

    def test_sql_infinite_recursion_is_stopped(self):
        res = run_sql_query("WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM r) SELECT count(*) FROM r",
                            timeout_seconds=1)
        self.assertEqual(res.status, 'time_limit_exceeded')

    @override_settings(SANDBOX_ALLOW_NATIVE=False)
    def test_native_languages_disabled_by_default(self):
        from apps.sandbox.runner import run_cpp_code, run_java_code
        self.assertEqual(run_cpp_code("int main(){}").status, 'runtime_unavailable')
        self.assertEqual(run_java_code("class Solution{}").status, 'runtime_unavailable')


class GradingTests(TestCase):
    def test_no_tests_never_accepted(self):
        res = grade_against_tests('python', "print(1)", [], is_submit=True)
        self.assertFalse(res['is_passed'])
        self.assertEqual(res['status'], 'no_tests')

    def test_hardcoded_output_fails_hidden_test(self):
        tests = [TestSpec("2 3", "5", False), TestSpec("10 20", "30", True)]
        res = grade_against_tests('python', "print(5)", tests, is_submit=True)
        self.assertFalse(res['is_passed'])
        self.assertEqual(res['passed_count'], 1)
        hidden = res['details'][1]
        self.assertEqual(hidden['expected'], "[Yashirin natija]")
        self.assertEqual(hidden['actual_stdout'], "")

    def test_function_mode_compares_return_value(self):
        tests = [TestSpec("3, 4", "7", False), TestSpec("10, -2", "8", True)]
        ok = grade_against_tests('python', "def add(a, b):\n    print('debug')\n    return a + b", tests,
                                 is_submit=True, function_name='add')
        self.assertTrue(ok['is_passed'], ok)
        bad = grade_against_tests('python', "def add(a, b):\n    print(a + b)", tests,
                                  is_submit=True, function_name='add')
        self.assertFalse(bad['is_passed'])

    def test_fill_blank_marker_rejected(self):
        res = grade_against_tests('python', "print(___)", [TestSpec("", "1")], is_submit=True, task_format='fill_blank')
        self.assertFalse(res['is_passed'])
        self.assertIn('___', res['error_message'])


class LabFormatAndXpTests(TestCase):
    def setUp(self):
        cache.clear()
        self.lang = LabLanguage.objects.create(code='python', name='Python')
        self.student = User.objects.create_user(phone='+998931112233', password='Talaba12345', full_name='Ali')
        self.client = Client()
        self.client.force_login(self.student)

    def _task(self, **kw):
        defaults = dict(title='T', slug='t1', language=self.lang, description='d', status=ContentStatus.PUBLISHED, xp_reward=15)
        defaults.update(kw)
        return LabTask.objects.create(**defaults)

    def _exec(self, task, **payload):
        return self.client.post(reverse('laboratory:execute', args=[task.slug]), data=json.dumps(payload),
                                content_type='application/json').json()

    def test_multiple_choice_task(self):
        task = self._task(task_format='multiple_choice', choice_options="list\ntuple\nstr\ndict", correct_choices="2,3")
        self.assertFalse(self._exec(task, action='submit', answer=[2])['is_passed'])
        data = self._exec(task, action='submit', answer=[3, 2])
        self.assertTrue(data['is_passed'])
        self.assertEqual(data['xp_awarded'], 15)

    def test_predict_output_task(self):
        task = self._task(task_format='predict_output', starter_code="print(True + True)")
        TaskTestCase.objects.create(task=task, stdin='', expected_output='2')
        self.assertFalse(self._exec(task, action='submit', answer='True')['is_passed'])
        self.assertTrue(self._exec(task, action='submit', answer=' 2 \n')['is_passed'])

    def test_reorder_task(self):
        task = self._task(task_format='reorder', sample_solution="a = 2\nb = a * 3\nprint(b)")
        self.assertFalse(self._exec(task, action='submit', answer=[2, 1, 0])['is_passed'])
        self.assertTrue(self._exec(task, action='submit', answer=[0, 1, 2])['is_passed'])

    def test_write_test_task(self):
        task = self._task(task_format='write_test',
                          sample_solution="def is_pal(s):\n    s = s.lower()\n    return s == s[::-1]",
                          mutant_solutions="def is_pal(s):\n    return s == s[::-1]\n# ---\ndef is_pal(s):\n    return True")
        weak = self._exec(task, action='submit', code="assert is_pal('abba')")
        self.assertFalse(weak['is_passed'])
        strong = self._exec(task, action='submit', code="assert is_pal('Anna')\nassert not is_pal('abc')")
        self.assertTrue(strong['is_passed'], strong)

    def test_xp_awarded_once_and_logged(self):
        task = self._task()
        TaskTestCase.objects.create(task=task, stdin='2', expected_output='4')
        for _ in range(2):
            self._exec(task, action='submit', code="n=int(input())\nprint(n*2)")
        self.student.refresh_from_db()
        self.assertEqual(self.student.xp, 15)
        self.assertEqual(XPEvent.objects.filter(user=self.student, reason='lab').count(), 1)

    def test_viewing_solution_before_solving_forfeits_xp(self):
        task = self._task(sample_solution="n=int(input())\nprint(n*2)")
        TaskTestCase.objects.create(task=task, stdin='2', expected_output='4')
        reveal_url = reverse('laboratory:reveal_solution', args=[task.slug])
        self.assertEqual(self.client.post(reveal_url).status_code, 403)
        for _ in range(3):
            self._exec(task, action='submit', code="print(0)")
        resp = self.client.post(reveal_url).json()
        self.assertTrue(resp['ok'])
        self.assertTrue(resp['xp_forfeited'])
        data = self._exec(task, action='submit', code="n=int(input())\nprint(n*2)")
        self.assertTrue(data['is_passed'])
        self.assertEqual(data['xp_awarded'], 0)
        self.student.refresh_from_db()
        self.assertEqual(self.student.xp, 0)

    def test_run_rate_limit(self):
        task = self._task()
        TaskTestCase.objects.create(task=task, stdin='2', expected_output='4')
        with self.settings(CODE_RUN_RATE_LIMIT=2):
            self._exec(task, action='run', code="print(4)")
            self._exec(task, action='run', code="print(4)")
            resp = self.client.post(reverse('laboratory:execute', args=[task.slug]),
                                    data=json.dumps({'action': 'run', 'code': 'print(4)'}), content_type='application/json')
            self.assertEqual(resp.status_code, 429)

    def test_invalid_json_returns_400_not_500(self):
        task = self._task()
        resp = self.client.post(reverse('laboratory:execute', args=[task.slug]), data='[1,2', content_type='application/json')
        self.assertEqual(resp.status_code, 400)


class AssignmentRulesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user(phone='+998931112244', password='Talaba12345', full_name='Vali')
        self.client = Client()
        self.client.force_login(self.student)

    def _quiz(self, **kw):
        asg = Assignment.objects.create(title='Q', slug=kw.pop('slug', 'q1'), description='d',
                                        submission_format=SubmissionFormat.QUIZ, status=ContentStatus.PUBLISHED, **kw)
        q = AssignmentQuestion.objects.create(assignment=asg, question_text='2+2?', choice_a='4', choice_b='5', correct_choice='A')
        return asg, q

    def _submit(self, asg, answers):
        return self.client.post(reverse('courses:assignment_submit', args=[asg.slug]),
                                data=json.dumps({'answers': answers}), content_type='application/json')

    def test_max_attempts_enforced_and_answers_hidden_until_end(self):
        asg, q = self._quiz(max_attempts=2)
        first = self._submit(asg, {str(q.id): 'B'}).json()
        self.assertFalse(first['is_passed'])
        self.assertNotIn('answers', first)  # to'g'ri javob oshkor qilinmaydi
        second = self._submit(asg, {str(q.id): 'B'}).json()
        self.assertIn('answers', second)    # urinishlar tugadi - endi ko'rsatiladi
        self.assertEqual(self._submit(asg, {str(q.id): 'A'}).status_code, 403)

    def test_closed_assignment_rejects_submission(self):
        asg, q = self._quiz(is_open=False)
        self.assertEqual(self._submit(asg, {str(q.id): 'A'}).status_code, 403)

    def test_timed_assessment_requires_start_and_late_scores_zero(self):
        asg, q = self._quiz(slug='timed', assignment_type=AssignmentType.ASSESSMENT, duration_minutes=10)
        self.assertEqual(self._submit(asg, {str(q.id): 'A'}).status_code, 403)
        self.client.get(reverse('courses:assignment_detail', args=[asg.slug]) + '?boshlash=1')
        start = AssignmentStart.objects.get(user=self.student, assignment=asg)
        AssignmentStart.objects.filter(pk=start.pk).update(started_at=timezone.now() - timedelta(minutes=15))
        data = self._submit(asg, {str(q.id): 'A'}).json()
        self.assertEqual(data['score'], 0)
        self.assertFalse(data['is_passed'])

    def test_code_assignment_uses_multiple_tests(self):
        py = LabLanguage.objects.create(code='python', name='Python')
        asg = Assignment.objects.create(title='C', slug='c1', description='d', language=py,
                                        submission_format=SubmissionFormat.CODE, status=ContentStatus.PUBLISHED)
        AssignmentTestCase.objects.create(assignment=asg, stdin='6', expected_output='8', order=1)
        AssignmentTestCase.objects.create(assignment=asg, stdin='10', expected_output='55', is_hidden=True, order=2)
        url = reverse('courses:assignment_submit', args=[asg.slug])
        cheat = self.client.post(url, data=json.dumps({'code': 'print(8)'}), content_type='application/json').json()
        self.assertFalse(cheat['is_passed'])
        good = "n=int(input())\na,b=0,1\nfor _ in range(n): a,b=b,a+b\nprint(a)"
        ok = self.client.post(url, data=json.dumps({'code': good}), content_type='application/json').json()
        self.assertTrue(ok['is_passed'])
        self.assertEqual(ok['xp_awarded'], asg.xp_reward)


class AdminInputTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(phone='+998901110000', password='Admin12345', full_name='Admin')
        self.lang = LabLanguage.objects.create(code='python', name='Python')
        self.client = Client()
        self.client.force_login(self.admin)

    def _post(self, url, **extra):
        data = {'title': 'Kvadrat', 'language': self.lang.id, 'description': 'n^2', 'task_format': 'code_writing',
                'difficulty': 'easy', 'status': 'published', 'xp_reward': 10}
        data.update(extra)
        return self.client.post(url, data)

    def test_publish_without_tests_stays_draft(self):
        self._post(reverse('admin_panel:lab_create'), slug='no-tests')
        self.assertEqual(LabTask.objects.get(slug='no-tests').status, ContentStatus.DRAFT)

    def test_wrong_expected_output_blocks_publish_and_fill_from_reference(self):
        url = reverse('admin_panel:lab_create')
        self._post(url, slug='kv', sample_solution="n=int(input())\nprint(n*n)",
                   tc_id=['', ''], tc_stdin=['3', '4\n'], tc_expected=['9', '15'], tc_hidden=['0', '1'])
        task = LabTask.objects.get(slug='kv')
        self.assertEqual(task.status, ContentStatus.DRAFT)  # etalon 2-testdan o'tmadi
        ids = list(task.test_cases.order_by('order').values_list('id', flat=True))
        self._post(reverse('admin_panel:lab_edit', args=['kv']), slug='kv', action='fill_expected',
                   sample_solution="n=int(input())\nprint(n*n)",
                   tc_id=[str(i) for i in ids], tc_stdin=['3', '4'], tc_expected=['', ''], tc_hidden=['0', '1'])
        task.refresh_from_db()
        self.assertEqual(list(task.test_cases.order_by('order').values_list('expected_output', flat=True)), ['9', '16'])
        self.assertEqual(task.status, ContentStatus.PUBLISHED)

    def test_multiline_stdin_and_editing_existing_test(self):
        url = reverse('admin_panel:lab_create')
        self._post(url, slug='ml', tc_id=[''], tc_stdin=['5\n12'], tc_expected=['17'], tc_hidden=['0'])
        tc = LabTask.objects.get(slug='ml').test_cases.get()
        self.assertEqual(tc.stdin, '5\n12')
        self._post(reverse('admin_panel:lab_edit', args=['ml']), slug='ml',
                   tc_id=[str(tc.id)], tc_stdin=['1\n2'], tc_expected=['3'], tc_hidden=['0'])
        tc.refresh_from_db()
        self.assertEqual((tc.stdin, tc.expected_output), ('1\n2', '3'))

    def test_quiz_question_with_empty_correct_option_rejected(self):
        resp = self.client.post(reverse('admin_panel:assignment_create'), {
            'title': 'Sinov', 'description': 'd', 'submission_format': 'quiz', 'assignment_type': 'homework',
            'status': 'published', 'q_id': [''], 'q_text': ['Savol?'], 'q_a': ['1'], 'q_b': ['2'],
            'q_c': [''], 'q_d': [''], 'q_correct': ['C'], 'q_expl': [''],
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Assignment.objects.filter(title='Sinov').exists())

    def test_preview_toggle_rejects_external_redirect(self):
        resp = self.client.post(reverse('admin_panel:toggle_preview_mode'), {'mode': 'on', 'next': '//evil.example.com/'})
        self.assertNotIn('evil.example.com', resp['Location'])


class AccountAndLeaderboardTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_login_bruteforce_is_throttled(self):
        User.objects.create_user(phone='+998935550011', password='Parol12345', full_name='X')
        client = Client()
        with self.settings(LOGIN_RATE_LIMIT=3):
            for _ in range(3):
                client.post(reverse('accounts:login'), {'phone': '+998935550011', 'password': 'wrong'})
            resp = client.post(reverse('accounts:login'), {'phone': '+998935550011', 'password': 'Parol12345'})
            self.assertEqual(resp.status_code, 429)

    def test_weekly_leaderboard_uses_recent_xp_only(self):
        old = User.objects.create_user(phone='+998935550012', password='Parol12345', full_name='Eski', xp=500)
        XPEvent.objects.create(user=old, amount=500, reason='legacy', created_at=timezone.now() - timedelta(days=40))
        new = User.objects.create_user(phone='+998935550013', password='Parol12345', full_name='Yangi', xp=20)
        XPEvent.objects.create(user=new, amount=20, reason='lab')
        client = Client()
        client.force_login(new)
        resp = client.get(reverse('results:leaderboard') + '?davr=weekly')
        names = [u.full_name for u in resp.context['top_students']]
        self.assertEqual(names, ['Yangi'])
        self.assertEqual(resp.context['user_rank'], 1)

    def test_password_change_keeps_current_session(self):
        user = User.objects.create_user(phone='+998935550014', password='Parol12345', full_name='P')
        client = Client()
        client.post(reverse('accounts:login'), {'phone': '+998935550014', 'password': 'Parol12345'})
        client.post(reverse('accounts:profile'), {'action': 'change_password', 'old_password': 'Parol12345',
                                                  'new_password': 'YangiParol1', 'confirm_password': 'YangiParol1'})
        self.assertEqual(client.get(reverse('accounts:cabinet')).status_code, 200)

    def test_exercise_answer_flow(self):
        user = User.objects.create_user(phone='+998935550015', password='Parol12345', full_name='M')
        sec = Section.objects.create(name='S', slug='s')
        book = Book.objects.create(section=sec, title='B', slug='b')
        ch = Chapter.objects.create(book=book, title='C', slug='c', content='x', student_work='Dastur yozing')
        client = Client()
        client.force_login(user)
        self.assertContains(client.get(reverse('courses:exercises')), 'B')
        client.post(reverse('courses:exercise_detail', args=['b', 'c']), {'answer_text': 'Yozdim'})
        self.assertEqual(ChapterExerciseAnswer.objects.get(user=user, chapter=ch).status, 'submitted')

    def test_heartbeat_accepts_beacon_form_data(self):
        user = User.objects.create_user(phone='+998935550016', password='Parol12345', full_name='H')
        sec = Section.objects.create(name='S2', slug='s2')
        book = Book.objects.create(section=sec, title='B2', slug='b2')
        ch = Chapter.objects.create(book=book, title='C', slug='c', content='x')
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        client.get(reverse('courses:chapter_read', args=['b2', 'c']))
        token = client.cookies['csrftoken'].value
        resp = client.post(reverse('courses:reading_heartbeat_api'), {
            'item_type': 'chapter', 'item_id': ch.id, 'delta_seconds': 5, 'scroll_percent': 40,
            'video_percent': 0, 'csrfmiddlewaretoken': token,
        })
        self.assertEqual(resp.status_code, 200)
