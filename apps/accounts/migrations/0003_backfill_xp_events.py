from django.db import migrations
from django.db.models import Sum


def forwards(apps, schema_editor):
    """
    Mavjud XP ballarini XPEvent tarixiga ko'chiradi: yechilgan lab masalalari va
    o'tilgan vazifalar o'z sanasi bilan, qolgan farq esa ro'yxatdan o'tgan sanaga yoziladi.
    """
    User = apps.get_model('accounts', 'User')
    XPEvent = apps.get_model('accounts', 'XPEvent')
    UserTaskProgress = apps.get_model('results', 'UserTaskProgress')
    AssignmentSubmission = apps.get_model('courses', 'AssignmentSubmission')

    for user in User.objects.filter(xp__gt=0):
        if XPEvent.objects.filter(user=user).exists():
            continue
        events = []
        for prog in UserTaskProgress.objects.filter(user=user, is_solved=True).select_related('task'):
            when = prog.first_solved_at or prog.last_attempt_at or user.date_joined
            events.append(XPEvent(user=user, amount=prog.task.xp_reward, reason='lab',
                                  object_id=prog.task_id, created_at=when))
        seen = set()
        for sub in AssignmentSubmission.objects.filter(user=user, is_passed=True).select_related('assignment').order_by('submitted_at'):
            if sub.assignment_id in seen:
                continue
            seen.add(sub.assignment_id)
            events.append(XPEvent(user=user, amount=sub.assignment.xp_reward, reason='assignment',
                                  object_id=sub.assignment_id, created_at=sub.submitted_at))
        total = sum(e.amount for e in events)
        if total > user.xp:
            # Tarix XP dan ko'p bo'lsa (masalan, admin XP ni kamaytirgan) - mutanosib ravishda faqat farqni yozamiz
            events = []
            total = 0
        if user.xp - total > 0:
            events.append(XPEvent(user=user, amount=user.xp - total, reason='legacy', created_at=user.date_joined))
        XPEvent.objects.bulk_create(events)


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0002_xpevent'),
        ('results', '0002_usertaskprogress_solution_viewed_and_more'),
        ('courses', '0007_backfill_assignment_tests'),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
