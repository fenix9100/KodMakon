import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / 'apps'))

import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.test import Client
from apps.accounts.models import User
from apps.laboratory.models import LabTask
from apps.results.models import Submission

student = User.objects.filter(role=User.Role.STUDENT).first()
client = Client()
client.force_login(student)

test_scenarios = [
    ('python', 'begin22', 'a = input()\nb = input()\nprint(b, a)', 'To\'g\'ri yechim (Python)'),
    ('python', 'begin22', 'a = input(\nprint(a)', 'Sintaksis xatosi (Python)'),
    ('go', 'go-hello-world', 'package main\nimport "fmt"\nfunc main() {\n    fmt.Println("Salom Go!")\n}', 'To\'g\'ri yechim (Go)'),
    ('go', 'go-hello-world', 'package main\nfunc main( {\n    fmt.Println("xato")\n}', 'Sintaksis xatosi (Go)'),
    ('java', 'java-hello-world', 'public class Solution {\n    public static void main(String[] args) {\n        System.out.println("Salom Java!");\n    }\n}', 'To\'g\'ri yechim (Java)'),
    ('java', 'java-hello-world', 'public class Solution {\n    public static void main(String[] args) {\n        System.out.println("xato"\n    }\n}', 'Sintaksis xatosi (Java)'),
]

print('=== TALABA INTERFEYSI ORQALI TOPSHIRISH TESTLARI ===')
for lang, slug, code, label in test_scenarios:
    task = LabTask.objects.get(slug=slug)
    resp = client.post(
        f'/lab/{slug}/execute/',
        data={'code': code, 'action': 'submit'},
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    data = resp.json()
    last_sub = Submission.objects.filter(user=student, task=task).order_by('-id').first()
    
    # Talaba ko'radigan xabar
    student_msg = ""
    if data.get('details'):
        first_detail = data['details'][0]
        student_msg = first_detail.get('error_message') or first_detail.get('actual_stderr') or first_detail.get('compiler_output')
    if not student_msg:
        student_msg = data.get('error_message') or (last_sub.stderr if last_sub else '') or "Muvaffaqiyatli qabul qilindi"

    student_msg_clean = student_msg.strip().replace('\n', ' ')
    if len(student_msg_clean) > 60:
        student_msg_clean = student_msg_clean[:60] + "..."

    print(f"Til: {lang.upper():<6} | Sinov: {label:<25} | Status: {data.get('status'):<20} | DB is_passed: {str(last_sub.is_passed):<5} | Talaba ko'rgan xabar: {student_msg_clean}")
