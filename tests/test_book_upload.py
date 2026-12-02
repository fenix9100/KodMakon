"""Kitob/material yuklash: turini avtomatik aniqlash, PPTX slaydlari (rasm bilan), xavfsizlik."""
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Section, Book, Material, ContentStatus
from apps.courses.services import detect_material_type

MEDIA_TMP = tempfile.mkdtemp(prefix='km_media_test_')

PNG_1PX = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
           b'\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82')


def make_pdf(pages=2):
    objs, offsets = [], []
    kids = ' '.join(f'{3 + i * 2} 0 R' for i in range(pages))
    objs.append('<< /Type /Catalog /Pages 2 0 R >>')
    objs.append(f'<< /Type /Pages /Kids [{kids}] /Count {pages} >>')
    for i in range(pages):
        content = f'BT /F1 24 Tf 72 720 Td (Sahifa {i + 1}) Tj ET'
        objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + i * 2} 0 R '
                    f'/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>')
        objs.append(f'<< /Length {len(content)} >>\nstream\n{content}\nendstream')
    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    for n, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f'{n} 0 obj\n{body}\nendobj\n'.encode())
    xref = out.tell()
    out.write(f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode())
    for off in offsets:
        out.write(f'{off:010d} 00000 n \n'.encode())
    out.write(f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode())
    return out.getvalue()


def make_pptx():
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "O'zgaruvchilar"
    s1.placeholders[1].text_frame.text = "Nomlash qoidalari"
    s1.placeholders[1].text_frame.add_paragraph().text = "Turlar: int, str"
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Sxema"
    s2.shapes.add_picture(io.BytesIO(PNG_1PX), Inches(1), Inches(2), Inches(2), Inches(2))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def make_docx():
    import docx
    d = docx.Document()
    d.add_heading('Kirish', 1)
    d.add_paragraph('Salom dunyo')
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def up(name, data):
    return SimpleUploadedFile(name, data)


class DetectTypeTests(TestCase):
    def test_detects_by_content(self):
        self.assertEqual(detect_material_type(up('kitob.pdf', make_pdf()))[0], 'pdf')
        self.assertEqual(detect_material_type(up('slayd.pptx', make_pptx()))[0], 'pptx')
        self.assertEqual(detect_material_type(up('hujjat.docx', make_docx()))[0], 'docx')
        self.assertEqual(detect_material_type(up('dars.html', b'<!DOCTYPE html><html><body>Hi</body></html>'))[0], 'html')
        self.assertEqual(detect_material_type(up('konspekt.md', '# Sarlavha\nMatn'.encode()))[0], 'text')
        self.assertEqual(detect_material_type(up('arxiv.zip', b'PK\x03\x04' + b'\x00' * 40))[0], 'other')  # yuklab olish uchun

    def test_wrong_extension_is_corrected_by_content(self):
        # PDF fayl .bin bilan yuklansa ham PDF deb topiladi; slayd .zip nomi bilan yuklansa ham — slayd
        self.assertEqual(detect_material_type(up('noma_lum.bin', make_pdf()))[0], 'pdf')
        self.assertEqual(detect_material_type(up('slaydlar.zip', make_pptx()))[0], 'pptx')

    def test_fake_and_dangerous_files_rejected(self):
        mtype, err = detect_material_type(up('kitob.pdf', b'bu aslida matn'))
        self.assertIsNone(mtype)
        self.assertIn('mos emas', err)
        self.assertIsNone(detect_material_type(up('virus.exe', b'MZ\x90\x00'))[0])
        self.assertIsNone(detect_material_type(up('rasm.pdf', b'MZ\x90\x00' + b'\x00' * 50))[0])
        self.assertIsNone(detect_material_type(up('x.svg', b'<svg onload=alert(1)>'))[0])


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class BookUploadFlowTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_superuser(phone='+998901119900', password='Admin12345', full_name='Admin')
        self.section = Section.objects.create(name='Python', slug='python')
        self.client = Client()
        self.client.force_login(self.admin)

    def test_create_book_with_files_auto_detects_types(self):
        resp = self.client.post(reverse('admin_panel:book_create'), {
            'title': 'Python darsligi', 'section': self.section.id, 'status': 'published',
            'book_files': [up('1-bob.pdf', make_pdf()), up('Taqdimot_1.pptx', make_pptx()), up('konspekt.md', b'# Bob\nMatn')],
        })
        self.assertEqual(resp.status_code, 302)
        book = Book.objects.get(title='Python darsligi')
        types = dict(book.materials.values_list('title', 'material_type'))
        self.assertEqual(types, {'1 bob': 'pdf', 'Taqdimot 1': 'pptx', 'Konspekt': 'text'})
        self.assertEqual(book.materials.get(material_type='text').text_content, '# Bob\nMatn')

    def test_single_file_takes_book_title_and_bad_file_reported(self):
        self.client.post(reverse('admin_panel:book_create'), {
            'title': 'Algoritmlar', 'section': self.section.id, 'status': 'published',
            'book_files': [up('x.pdf', make_pdf())],
        })
        book = Book.objects.get(title='Algoritmlar')
        self.assertEqual(book.materials.get().title, 'Algoritmlar')
        resp = self.client.post(reverse('admin_panel:material_bulk_upload', args=[book.slug]),
                                {'files': [up('soxta.pdf', b'matn'), up('ok.pdf', make_pdf())]}, follow=True)
        self.assertEqual(book.materials.count(), 2)
        self.assertContains(resp, 'mos emas')

    def test_material_form_auto_type_and_title_from_file(self):
        book = Book.objects.create(title='K', slug='k', section=self.section, status=ContentStatus.PUBLISHED)
        self.client.post(reverse('admin_panel:material_create', args=[book.slug]),
                         {'title': '', 'material_type': 'auto', 'status': 'published', 'file': up('Ma_ruza-2.pptx', make_pptx())})
        mat = book.materials.get()
        self.assertEqual((mat.title, mat.material_type), ('Ma ruza 2', 'pptx'))

    def test_pptx_slides_render_with_text_and_images(self):
        book = Book.objects.create(title='K', slug='k', section=self.section, status=ContentStatus.PUBLISHED, is_public_free=True)
        self.client.post(reverse('admin_panel:material_create', args=[book.slug]),
                         {'title': 'Slayd', 'material_type': 'auto', 'status': 'published', 'file': up('s.pptx', make_pptx())})
        mat = book.materials.get()
        resp = self.client.get(reverse('courses:material_read', args=[book.slug, mat.slug]))
        self.assertContains(resp, "O&#x27;zgaruvchilar")
        self.assertContains(resp, 'Turlar: int, str')
        self.assertContains(resp, '/pptx_cache/')
        self.assertContains(resp, 'class="slide"', count=2)

    def test_pdf_uses_pdfjs_viewer(self):
        book = Book.objects.create(title='K', slug='k', section=self.section, status=ContentStatus.PUBLISHED, is_public_free=True)
        Material.objects.create(book=book, title='P', slug='p', material_type='pdf', file=up('p.pdf', make_pdf()))
        resp = self.client.get(reverse('courses:material_read', args=[book.slug, 'p']))
        self.assertContains(resp, 'data-pdf-src=')
        self.assertNotContains(resp, '<embed')

    def test_html_material_sandboxed_without_same_origin(self):
        book = Book.objects.create(title='K', slug='k', section=self.section, status=ContentStatus.PUBLISHED, is_public_free=True)
        Material.objects.create(book=book, title='H', slug='h', material_type='html', text_content='<p>x</p>')
        resp = self.client.get(reverse('courses:material_html_iframe', args=[book.slug, 'h']))
        csp = resp['Content-Security-Policy']
        self.assertIn('sandbox allow-scripts', csp)
        self.assertNotIn('allow-same-origin', csp)
        self.assertIn("connect-src 'none'", csp)
