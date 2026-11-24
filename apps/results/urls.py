from django.urls import path
from . import views

app_name = 'results'

urlpatterns = [
    path('natijalarim/', views.my_results_view, name='my_results'),
    path('faollar/', views.leaderboard_view, name='leaderboard'),
    path('boshqaruv/statistika/', views.admin_stats_view, name='admin_stats'),
]
