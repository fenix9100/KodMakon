"""Ilova qobig'i: sidebar, pastki suzuvchi navigatsiya, mavzu tugmasi, o'zbek tili va xato sahifalari."""
import re

from django.test import TestCase, Client, override_settings
from django.urls import reverse

from apps.accounts.models import User


def bottom_nav(html):
    m = re.search(r'<nav class="bottom-nav".*?</nav>', html, re.S)
    return m.group(0) if m else ''


class ShellTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(phone='+998931117700', password='Talaba12345', full_name='Ali')
        self.c = Client()
        self.c.force_login(self.student)

    def test_student_bottom_nav_has_five_primary_destinations(self):
        nav = bottom_nav(self.c.get(reverse('courses:catalog')).content.decode())
        hrefs = re.findall(r'<a href="([^"]+)"', nav)
        self.assertEqual(hrefs, [reverse('courses:catalog'), reverse('courses:paths'), reverse('laboratory:list'),
                                 reverse('courses:homework'), reverse('accounts:cabinet')])

    def test_active_item_follows_route_including_nested_pages(self):
        cases = {
            reverse('courses:paths'): "Yo'llar",
            reverse('laboratory:list'): 'Lab',
            reverse('courses:homework'): 'Vazifalar',
            reverse('accounts:profile'): 'Profil',
            reverse('results:my_results'): 'Profil',
        }
        for url, label in cases.items():
            nav = bottom_nav(self.c.get(url).content.decode())
            active = re.findall(r'class="active" aria-current="page">.*?<span class="bn-label">([^<]+)</span>', nav, re.S)
            self.assertEqual(active, [label], url)

    def test_sidebar_and_mobile_menu_keep_secondary_sections(self):
        html = self.c.get(reverse('courses:catalog')).content.decode()
        self.assertIn('class="app-sidebar"', html)
        for name in ('courses:exercises', 'sandbox:terminal', 'results:leaderboard', 'courses:search'):
            self.assertIn(reverse(name), html)

    def test_language_switcher_removed_and_theme_toggle_present(self):
        html = self.c.get(reverse('courses:catalog')).content.decode()
        self.assertNotIn('class="lang-switch"', html)
        self.assertNotIn('class="lang-code"', html)
        self.assertNotIn('class="sheet-lang"', html)
        self.assertIn('id="themeToggle"', html)
        self.assertIn('class="theme-switch-btn"', html)

    def test_uzbek_is_enforced_regardless_of_headers_or_cookies(self):
        self.client.cookies['km_lang'] = 'en'
        html = self.client.get(reverse('courses:catalog'), HTTP_ACCEPT_LANGUAGE='en').content.decode()
        self.assertIn('<html lang="uz"', html)
        self.assertIn('Bosh sahifa', html)

    @override_settings(DEBUG=False)
    def test_custom_404_page(self):
        resp = self.client.get('/mavjud-emas-sahifa/')
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, 'class="state is-info"', status_code=404)
        self.assertContains(resp, 'Sahifa topilmadi', status_code=404)
