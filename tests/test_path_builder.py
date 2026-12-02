"""O'quv yo'li konstruktori (bir martada saqlash) va talaba uchun yo'l xaritasi."""
from django.test import TestCase, Client
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Section, Book, Chapter, ContentStatus, LearningPath, LearningPathStep, Assignment
from apps.laboratory.models import LabLanguage, LabTask


class PathBuilderTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(phone='+998901118800', password='Admin12345', full_name='Admin')
        self.client = Client()
        self.client.force_login(self.admin)
        sec = Section.objects.create(name='Python', slug='python')
        self.lang = LabLanguage.objects.create(code='python', name='Python')
        self.book = Book.objects.create(title='Asoslar', slug='asoslar', section=sec, status=ContentStatus.PUBLISHED)
        Chapter.objects.create(book=self.book, chapter_number=1, title='Kirish', slug='kirish', content='x ' * 50,
                               status=ContentStatus.PUBLISHED)
        self.lab = LabTask.objects.create(title='Yig', slug='yig', language=self.lang, description='d', book=self.book,
                                          status=ContentStatus.PUBLISHED)
        self.asg = Assignment.objects.create(title='Uy', slug='uy', description='d', status=ContentStatus.PUBLISHED)

    def post_rows(self, url, rows, **extra):
        data = {'title': 'Python yo\'li', 'description': 'Boshlovchilar uchun', 'status': 'published', 'builder': '1',
                'row_id': [r[0] for r in rows], 'row_type': [r[1] for r in rows],
                'row_target': [str(r[2]) for r in rows], 'row_req': [r[3] for r in rows]}
        data.update(extra)
        return self.client.post(url, data)

    def test_create_with_steps_in_one_save(self):
        self.post_rows(reverse('admin_panel:path_create'),
                       [('', 'book', self.book.id, '1'), ('', 'lab', self.lab.id, '1'), ('', 'assignment', self.asg.id, '0')])
        path = LearningPath.objects.get()
        steps = list(path.steps.order_by('order').values_list('step_type', 'order', 'is_required'))
        self.assertEqual(steps, [('book', 1, True), ('lab', 2, True), ('assignment', 3, False)])

    def test_reorder_remove_and_ignore_duplicates(self):
        self.post_rows(reverse('admin_panel:path_create'),
                       [('', 'book', self.book.id, '1'), ('', 'lab', self.lab.id, '1'), ('', 'assignment', self.asg.id, '1')])
        path = LearningPath.objects.get()
        ids = {s.step_type: s.id for s in path.steps.all()}
        self.post_rows(reverse('admin_panel:path_edit', args=[path.slug]),
                       [(str(ids['assignment']), 'assignment', self.asg.id, '1'), (str(ids['book']), 'book', self.book.id, '1'),
                        ('', 'book', self.book.id, '1')])   # lab olib tashlandi, kitob dublikati e'tiborsiz
        steps = list(path.steps.order_by('order').values_list('id', 'step_type'))
        self.assertEqual(steps, [(ids['assignment'], 'assignment'), (ids['book'], 'book')])

    def test_without_builder_flag_steps_are_not_wiped(self):
        self.post_rows(reverse('admin_panel:path_create'), [('', 'book', self.book.id, '1')])
        path = LearningPath.objects.get()
        self.client.post(reverse('admin_panel:path_edit', args=[path.slug]),
                         {'title': 'Yangi nom', 'description': 'd', 'status': 'published', 'builder': '0'})
        path.refresh_from_db()
        self.assertEqual(path.title, 'Yangi nom')
        self.assertEqual(path.steps.count(), 1)

    def test_form_shows_builder_with_book_children(self):
        resp = self.client.get(reverse('admin_panel:path_create'))
        self.assertContains(resp, 'id="builderData"')
        self.assertContains(resp, '"children": [["lab", %d]]' % self.lab.id)

    def test_student_list_and_detail_roadmap(self):
        self.post_rows(reverse('admin_panel:path_create'),
                       [('', 'book', self.book.id, '1'), ('', 'lab', self.lab.id, '1')])
        path = LearningPath.objects.get()
        student = User.objects.create_user(phone='+998931118801', password='Talaba12345', full_name='T')
        c = Client()
        c.force_login(student)
        resp = c.get(reverse('courses:paths'))
        self.assertContains(resp, reverse('courses:path_detail', args=[path.slug]))
        resp = c.get(reverse('courses:path_detail', args=[path.slug]))
        self.assertContains(resp, 'class="roadmap"')
        self.assertContains(resp, 'Keyingi qadam')
        self.assertContains(resp, 'rm-step locked')     # lab kitob o'qilmaguncha qulflangan

    def test_draft_path_hidden_from_students(self):
        p = LearningPath.objects.create(title='Q', slug='q', description='d', status=ContentStatus.DRAFT)
        student = User.objects.create_user(phone='+998931118802', password='Talaba12345', full_name='T')
        c = Client()
        c.force_login(student)
        self.assertEqual(c.get(reverse('courses:path_detail', args=[p.slug])).status_code, 404)
