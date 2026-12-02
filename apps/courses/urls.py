from django.urls import path
from . import views

app_name = 'courses'

urlpatterns = [
    path('', views.catalog_view, name='catalog'),
    path('kitoblar/', views.catalog_view, name='books'),
    path('yollar/', views.learning_paths_view, name='paths'),
    path('yollar/<slug:slug>/', views.path_detail_view, name='path_detail'),
    path('qidiruv/', views.search_view, name='search'),
    path('vazifa/', views.homework_list_view, name='homework'),
    path('vazifa/<slug:slug>/', views.assignment_detail_view, name='assignment_detail'),
    path('vazifa/<slug:slug>/bajarish/', views.assignment_submit_api, name='assignment_submit'),
    path('sinov/', views.assessments_view, name='assessments'),
    path('sinov/<slug:slug>/', views.assessment_redirect_detail, name='assessment_redirect'),
    path('oqish/<slug:book_slug>/<slug:chapter_slug>/', views.chapter_read_view, name='chapter_read'),
    path('kitob/<slug:book_slug>/<slug:chapter_slug>/', views.chapter_read_view, name='book_chapter'),
    path('material/<slug:book_slug>/<slug:material_slug>/', views.material_read_view, name='material_read'),
    path('material/<slug:book_slug>/<slug:material_slug>/html-iframe/', views.material_html_iframe_view, name='material_html_iframe'),
    path('mashq/', views.exercises_view, name='exercises'),
    path('mashq/<slug:book_slug>/<slug:chapter_slug>/', views.exercise_detail_view, name='exercise_detail'),
    path('api/oqish-yurak-urishi/', views.reading_heartbeat_api, name='reading_heartbeat_api'),
    path('api/bob-fikr/<int:chapter_id>/', views.chapter_feedback_api, name='chapter_feedback'),
]
