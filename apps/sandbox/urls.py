from django.urls import path
from . import views

app_name = 'sandbox'

urlpatterns = [
    path('', views.terminal_view, name='terminal'),
    path('ishga-tushirish/', views.terminal_run_api, name='terminal_run'),
]
