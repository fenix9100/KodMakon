"""Brend nomi, mobil pastki navigatsiya, login sahifasi tozaligi va admin kirishi."""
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
    def test_demo_accounts_never_shown_in_production(self):
        resp = self.client.get(reverse('accounts:login'))
        self.assertNotContains(resp, 'Admin123!')
        self.assertNotContains(resp, 'Talaba123!')
        self.assertNotContains(resp, 'demo hisoblar')

    @override_settings(DEBUG=True)
    def test_demo_accounts_never_shown_in_debug_either(self):
        resp = self.client.get(reverse('accounts:login'))
        self.assertNotContains(resp, 'Admin123!')
        self.assertNotContains(resp, 'Talaba123!')
        self.assertNotContains(resp, 'demo hisoblar')

    def test_admin_zero_phone_login_works_and_redirects_to_dashboard(self):
        User.objects.create_superuser(phone='+998000000000', password='Admin123!', full_name='Administrator')
        resp = self.client.post(reverse('accounts:login'), {
            'phone': '+998 00 000 00 00',
            'password': 'Admin123!',
        })
        self.assertRedirects(resp, reverse('admin_panel:dashboard'))
