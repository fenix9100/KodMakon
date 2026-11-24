from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('boshqaruv/', include('apps.courses.admin_urls', namespace='admin_panel')),
    path('', include('apps.courses.urls')),
    path('', include('apps.accounts.urls')),
    path('lab/', include('apps.laboratory.urls')),
    path('', include('apps.results.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
