"""Brend nomi, mobil pastki navigatsiya va demo parollar ko'rinishi."""
from django.test import TestCase, Client, override_settings
from django.urls import reverse

from apps.accounts.models import User


class BrandAndLayoutTests(TestCase):
    def test_site_name_from_settings(self):
        with override_settings(SITE_NAME='SinovNomi'):
            resp = self.client.get(reverse('accounts:login'))
        self.assertContains(resp, 'SinovNomi')
        self.assertNotContains(resp, 'PySphere')

    def test_bottom_nav_and_theme_toggle_present(self):
        resp = self.client.get(reverse('courses:catalog'))
        self.assertContains(resp, 'class="bottom-nav"')
        self.assertContains(resp, 'id="mobileMenu"')
        self.assertContains(resp, 'id="themeToggle"')

    def test_student_bottom_nav_has_cabinet(self):
        u = User.objects.create_user(phone='+998931234500', password='Talaba12345', full_name='Ali')
        c = Client()
        c.force_login(u)
        resp = c.get(reverse('courses:catalog'))
        self.assertContains(resp, reverse('accounts:cabinet'))
        self.assertContains(resp, reverse('sandbox:terminal'))

    @override_settings(DEBUG=False)
    def test_demo_passwords_hidden_in_production(self):
        resp = self.client.get(reverse('accounts:login'))
        self.assertNotContains(resp, 'Admin123!')

    @override_settings(DEBUG=True)
    def test_demo_passwords_shown_in_local_debug(self):
        resp = self.client.get(reverse('accounts:login'))
        self.assertContains(resp, 'Admin123!')
