from django.db import migrations


def forwards(apps, schema_editor):
    from apps.accounts.gamification import DEFAULT_BADGES
    Badge = apps.get_model('accounts', 'Badge')
    for b in DEFAULT_BADGES:
        Badge.objects.update_or_create(
            slug=b['slug'],
            defaults={k: b[k] for k in ('name', 'description', 'target_count', 'icon')},
        )


class Migration(migrations.Migration):
    dependencies = [('accounts', '0003_backfill_xp_events')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
