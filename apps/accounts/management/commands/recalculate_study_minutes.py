from django.core.management.base import BaseCommand
from django.db.models import Sum
from apps.accounts.models import User, DailyActivity


class Command(BaseCommand):
    help = "Talabalarning DailyActivity.minutes_spent yig'indisidan User.total_study_minutes qiymatini qayta hisoblaydi."

    def handle(self, *args, **options):
        updated_count = 0
        for user in User.objects.filter(role=User.Role.STUDENT):
            agg = DailyActivity.objects.filter(user=user).aggregate(total=Sum('minutes_spent'))
            total_mins = agg['total'] or 0
            if user.total_study_minutes != total_mins:
                user.total_study_minutes = total_mins
                user.save(update_fields=['total_study_minutes'])
                updated_count += 1
        self.stdout.write(self.style.SUCCESS(f"Jami {updated_count} ta talabaning o'qish vaqti (total_study_minutes) sinxronlashtirildi."))
