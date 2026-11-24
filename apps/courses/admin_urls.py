from django.urls import path
from . import admin_views

app_name = 'admin_panel'

urlpatterns = [
    path('', admin_views.admin_dashboard_view, name='dashboard'),
    
    # Kitoblar va Boblar
    path('kitoblar/', admin_views.admin_books_list_view, name='books_list'),
    path('kitoblar/yangi/', admin_views.admin_book_create_view, name='book_create'),
    path('kitoblar/<slug:slug>/tahrirlash/', admin_views.admin_book_edit_view, name='book_edit'),
    path('kitoblar/<slug:book_slug>/boblar/', admin_views.admin_chapters_list_view, name='chapters_list'),
    path('kitoblar/<slug:book_slug>/boblar/yangi/', admin_views.admin_chapter_create_view, name='chapter_create'),
    path('kitoblar/<slug:book_slug>/boblar/<slug:chapter_slug>/tahrirlash/', admin_views.admin_chapter_edit_view, name='chapter_edit'),
    
    # Laboratoriya mashg'ulotlari
    path('laboratoriya/', admin_views.admin_lab_list_view, name='lab_list'),
    path('laboratoriya/yangi/', admin_views.admin_lab_create_view, name='lab_create'),
    path('laboratoriya/<slug:slug>/tahrirlash/', admin_views.admin_lab_edit_view, name='lab_edit'),
    
    # Vazifalar va Sinovlar
    path('vazifalar/', admin_views.admin_assignments_list_view, name='assignments_list'),
    path('vazifalar/yangi/', admin_views.admin_assignment_create_view, name='assignment_create'),
    path('vazifalar/<slug:slug>/tahrirlash/', admin_views.admin_assignment_edit_view, name='assignment_edit'),
    
    # Talabalar topshiriqlari
    path('topshiriqlar/', admin_views.admin_submissions_view, name='submissions_list'),
]
