from django.urls import path
from . import admin_views

app_name = 'admin_panel'

urlpatterns = [
    path('', admin_views.admin_dashboard_view, name='dashboard'),
    
    # Kitoblar, Boblar va Materiallar
    path('kitoblar/', admin_views.admin_books_list_view, name='books_list'),
    path('kitoblar/yangi/', admin_views.admin_book_create_view, name='book_create'),
    path('kitoblar/<slug:slug>/tahrirlash/', admin_views.admin_book_edit_view, name='book_edit'),
    path('kitoblar/<slug:slug>/ochirish/', admin_views.admin_book_delete_view, name='book_delete'),
    path('kitoblar/<slug:book_slug>/boblar/', admin_views.admin_chapters_list_view, name='chapters_list'),
    path('kitoblar/<slug:book_slug>/boblar/yangi/', admin_views.admin_chapter_create_view, name='chapter_create'),
    path('kitoblar/<slug:book_slug>/boblar/<slug:chapter_slug>/tahrirlash/', admin_views.admin_chapter_edit_view, name='chapter_edit'),
    path('kitoblar/<slug:book_slug>/boblar/<slug:chapter_slug>/ochirish/', admin_views.admin_chapter_delete_view, name='chapter_delete'),
    path('kitoblar/<slug:book_slug>/materiallar/', admin_views.admin_materials_list_view, name='materials_list'),
    path('kitoblar/<slug:book_slug>/materiallar/yangi/', admin_views.admin_material_create_view, name='material_create'),
    path('kitoblar/<slug:book_slug>/materiallar/yuklash/', admin_views.admin_material_bulk_upload_view, name='material_bulk_upload'),
    path('kitoblar/<slug:book_slug>/materiallar/<slug:material_slug>/tahrirlash/', admin_views.admin_material_edit_view, name='material_edit'),
    path('kitoblar/<slug:book_slug>/materiallar/<slug:material_slug>/ochirish/', admin_views.admin_material_delete_view, name='material_delete'),
    
    # O'quv yo'llari (Learning Paths)
    path('oquv-yollari/', admin_views.admin_paths_list_view, name='paths_list'),
    path('oquv-yollari/yangi/', admin_views.admin_path_create_view, name='path_create'),
    path('oquv-yollari/<slug:slug>/tahrirlash/', admin_views.admin_path_edit_view, name='path_edit'),
    path('oquv-yollari/<slug:slug>/ochirish/', admin_views.admin_path_delete_view, name='path_delete'),
    
    # O'qish statistikasi (Vaqt va Skroll foizi)
    path('oqish-statistikasi/', admin_views.admin_reading_stats_view, name='reading_stats'),
    
    # Laboratoriya mashg'ulotlari
    path('laboratoriya/', admin_views.admin_lab_list_view, name='lab_list'),
    path('laboratoriya/yangi/', admin_views.admin_lab_create_view, name='lab_create'),
    path('laboratoriya/<slug:slug>/tahrirlash/', admin_views.admin_lab_edit_view, name='lab_edit'),
    path('laboratoriya/<slug:slug>/ochirish/', admin_views.admin_lab_delete_view, name='lab_delete'),
    
    # Vazifalar va Sinovlar
    path('vazifalar/', admin_views.admin_assignments_list_view, name='assignments_list'),
    path('vazifalar/yangi/', admin_views.admin_assignment_create_view, name='assignment_create'),
    path('vazifalar/<slug:slug>/tahrirlash/', admin_views.admin_assignment_edit_view, name='assignment_edit'),
    path('vazifalar/<slug:slug>/ochirish/', admin_views.admin_assignment_delete_view, name='assignment_delete'),
    
    # Talabalar topshiriqlari
    path('topshiriqlar/', admin_views.admin_submissions_view, name='submissions_list'),
    path('topshiriqlar/<int:submission_id>/baholash/', admin_views.admin_grade_submission_view, name='grade_submission'),
    
    # Mashq javoblari
    path('mashqlar/', admin_views.admin_exercises_view, name='exercises_list'),
    path('mashqlar/<int:answer_id>/', admin_views.admin_exercise_review_view, name='exercise_review'),

    # O'qituvchi (Admin) uchun O'quvchi sinov rejimi (Sandbox Preview Mode)
    # Tez nashr qilish / qoralamaga qaytarish
    path('holat/<str:kind>/<int:pk>/', admin_views.admin_toggle_status_view, name='toggle_status'),

    path('sinov-rejimi/', admin_views.admin_student_preview_hub_view, name='student_preview_hub'),
    path('sinov-rejimi/almashtirish/', admin_views.admin_toggle_preview_mode_view, name='toggle_preview_mode'),
]
