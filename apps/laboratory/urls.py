from django.urls import path
from . import views

app_name = 'laboratory'

urlpatterns = [
    path('', views.lab_list_view, name='list'),
    path('<slug:slug>/', views.lab_detail_view, name='detail'),
    path('<slug:slug>/execute/', views.lab_execute_api, name='execute'),
    path('<slug:slug>/yechim/', views.lab_reveal_solution_api, name='reveal_solution'),
]
