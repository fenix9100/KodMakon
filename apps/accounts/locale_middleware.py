"""
Interfeys tili — faqat o'zbek tili ('uz').
Brauzerning Accept-Language sarlavhasi yoki eski til cookie'lariga qaramasdan
doimo o'zbek tili faollashtiriladi.
"""
from django.conf import settings
from django.utils import translation


class CookieLocaleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = settings.LANGUAGE_CODE
        translation.activate(lang)
        request.LANGUAGE_CODE = lang
        response = self.get_response(request)
        response.headers.setdefault('Content-Language', lang)
        translation.deactivate()
        return response
