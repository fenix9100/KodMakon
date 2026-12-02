from django.db import migrations


def forwards(apps, schema_editor):
    """Eski kodli vazifalardagi bitta 'namuna kirish/kutilgan natija' juftligini test keysga ko'chiradi."""
    Assignment = apps.get_model('courses', 'Assignment')
    AssignmentTestCase = apps.get_model('courses', 'AssignmentTestCase')
    for asg in Assignment.objects.filter(submission_format='code'):
        if AssignmentTestCase.objects.filter(assignment=asg).exists():
            continue
        expected = (asg.expected_output or asg.sample_output or '').strip()
        if expected:
            AssignmentTestCase.objects.create(
                assignment=asg, stdin=asg.sample_input or '', expected_output=expected,
                is_hidden=False, order=1,
            )


class Migration(migrations.Migration):
    dependencies = [('courses', '0006_assignment_forbidden_constructs_and_more')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
