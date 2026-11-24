from django.contrib import admin
from .models import Submission, UserTaskProgress

@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ('user', 'task', 'status', 'is_passed', 'execution_time_ms', 'passed_tests_count', 'total_tests_count', 'submitted_at')
    list_filter = ('status', 'is_passed', 'task__language')
    search_fields = ('user__phone', 'user__full_name', 'task__title')
    readonly_fields = ('user', 'task', 'code', 'status', 'is_passed', 'compiler_output', 'stdout', 'stderr', 'execution_time_ms', 'submitted_at')
    ordering = ('-submitted_at',)


@admin.register(UserTaskProgress)
class UserTaskProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'task', 'is_solved', 'attempts_count', 'first_solved_at', 'last_attempt_at')
    list_filter = ('is_solved', 'task__language')
    search_fields = ('user__phone', 'user__full_name', 'task__title')
    ordering = ('-last_attempt_at',)
