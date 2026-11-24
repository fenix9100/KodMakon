from django.contrib import admin
from .models import LabLanguage, LabTask, TaskTestCase

class TaskTestCaseInline(admin.TabularInline):
    model = TaskTestCase
    extra = 1
    fields = ('order', 'stdin', 'expected_output', 'is_hidden')


@admin.register(LabLanguage)
class LabLanguageAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'status', 'version_info', 'editor_mode', 'order')
    list_editable = ('status', 'order')
    search_fields = ('name', 'code')


@admin.register(LabTask)
class LabTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'language', 'section', 'difficulty', 'task_format', 'xp_reward', 'status', 'order')
    list_filter = ('language', 'difficulty', 'task_format', 'status', 'section')
    list_editable = ('difficulty', 'task_format', 'xp_reward', 'status', 'order')
    search_fields = ('title', 'description', 'starter_code')
    prepopulated_fields = {'slug': ('title',)}
    inlines = [TaskTestCaseInline]


@admin.register(TaskTestCase)
class TaskTestCaseAdmin(admin.ModelAdmin):
    list_display = ('task', 'order', 'is_hidden', 'stdin', 'expected_output')
    list_filter = ('is_hidden', 'task__language')
    search_fields = ('task__title', 'stdin', 'expected_output')
