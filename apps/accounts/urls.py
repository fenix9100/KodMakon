from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('kirish/', views.login_view, name='login'),
    path('royxatdan-otish/', views.register_view, name='register'),
    path('chiqish/', views.logout_view, name='logout'),
    path('kabinet/', views.cabinet_view, name='cabinet'),
    path('profil/', views.profile_view, name='profile'),
    path('qurilma-ochirish/<int:device_id>/', views.remove_device_view, name='remove_device'),
]
