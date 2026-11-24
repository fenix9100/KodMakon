from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, UserDevice, Badge, UserBadge, DailyActivity

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('phone', 'full_name', 'role', 'xp', 'streak_days', 'is_staff', 'is_active', 'date_joined')
    list_filter = ('role', 'is_staff', 'is_active', 'hide_from_leaderboard')
    search_fields = ('phone', 'full_name', 'telegram')
    ordering = ('-date_joined',)
    fieldsets = (
        (None, {'fields': ('phone', 'password')}),
        ('Shaxsiy ma\'lumotlar', {'fields': ('full_name', 'telegram', 'avatar', 'role')}),
        ('O\'qish ko\'rsatkichlari', {'fields': ('xp', 'streak_days', 'total_study_minutes', 'last_activity_date', 'hide_from_leaderboard')}),
        ('Ruxsatlar', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Muhim sanalar', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('phone', 'full_name', 'role', 'password', 'is_staff', 'is_active')}
        ),
    )

@admin.register(UserDevice)
class UserDeviceAdmin(admin.ModelAdmin):
    list_display = ('user', 'device_name', 'ip_address', 'last_active')
    search_fields = ('user__phone', 'device_name', 'ip_address')

@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'category', 'target_count', 'icon')
    search_fields = ('name', 'slug')

@admin.register(UserBadge)
class UserBadgeAdmin(admin.ModelAdmin):
    list_display = ('user', 'badge', 'current_progress', 'is_unlocked', 'unlocked_at')
    list_filter = ('is_unlocked', 'badge')

@admin.register(DailyActivity)
class DailyActivityAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'minutes_spent', 'chapters_read', 'problems_solved')
    list_filter = ('date',)
