from django.contrib import admin
from .models import Section, Course, Book, Chapter, LearningPath, LearningPathItem, UserChapterProgress

class ChapterInline(admin.TabularInline):
    model = Chapter
    extra = 1
    fields = ('chapter_number', 'title', 'slug', 'is_free_preview', 'status', 'order')
    prepopulated_fields = {'slug': ('title',)}


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'execution_language_hint', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ('title', 'section', 'status', 'price_info', 'order')
    list_filter = ('status', 'section')
    list_editable = ('status', 'order')
    search_fields = ('title', 'description')
    prepopulated_fields = {'slug': ('title',)}


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ('title', 'section', 'course', 'is_public_free', 'status', 'order')
    list_filter = ('status', 'is_public_free', 'section')
    list_editable = ('status', 'is_public_free', 'order')
    search_fields = ('title', 'description')
    prepopulated_fields = {'slug': ('title',)}
    inlines = [ChapterInline]


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ('title', 'book', 'chapter_number', 'word_count', 'is_free_preview', 'status', 'order')
    list_filter = ('status', 'is_free_preview', 'book__section', 'book')
    list_editable = ('chapter_number', 'is_free_preview', 'status', 'order')
    search_fields = ('title', 'content', 'summary')
    prepopulated_fields = {'slug': ('title',)}


class LearningPathItemInline(admin.TabularInline):
    model = LearningPathItem
    extra = 1
    fields = ('step_number', 'book', 'note')


@admin.register(LearningPath)
class LearningPathAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('title',)
    prepopulated_fields = {'slug': ('title',)}
    inlines = [LearningPathItemInline]


@admin.register(UserChapterProgress)
class UserChapterProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'chapter', 'is_completed', 'reading_seconds', 'last_read_at', 'feedback')
    list_filter = ('is_completed', 'feedback')
    search_fields = ('user__phone', 'chapter__title')
