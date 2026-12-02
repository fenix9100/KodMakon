"""
Onlayn terminal (kod maydoni): istalgan qo'llab-quvvatlanadigan tilda kod yozib, kirish
ma'lumotlari bilan ishga tushirish. Baholanmaydi, XP berilmaydi.

Muhim: bu haqiqiy OS shell EMAS. Veb-foydalanuvchiga server shell'ini berish = serverni
topshirish. Har bir ishga tushirish laboratoriyadagi o'sha izolyatsiyalangan sandboxdan o'tadi.
"""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from apps.accounts import throttle
from .grading import run_code, runtime_available, normalize_lang, MAX_CODE_CHARS
from .runner import runtime_version, cpp_standard

MAX_STDIN_CHARS = 20000

# (kod, nomi, CodeMirror rejimi, fayl nomi, ishga tushirish buyrug'i, namuna)
TERMINAL_LANGUAGES = [
    ('python', 'Python', 'python', 'main.py', 'python main.py',
     'ism = input("Ismingiz: ")\nprint(f"Salom, {ism}!")\n\nsonlar = list(map(int, input().split()))\n'
     'print("Yig\'indi:", sum(sonlar))\n'),
    ('javascript', 'JavaScript · Node.js', 'javascript', 'main.js', 'node main.js',
     "const lines = require('fs').readFileSync(0, 'utf8').trim().split('\\n');\n"
     "const [a, b] = lines[0].split(' ').map(Number);\nconsole.log(`Yig'indi: ${a + b}`);\n"),
    ('go', 'Go', 'text/x-go', 'main.go', 'go run main.go',
     'package main\n\nimport "fmt"\n\nfunc main() {\n\tvar a, b int\n\tfmt.Scan(&a, &b)\n'
     '\tfmt.Println("Yig\'indi:", a+b)\n}\n'),
    ('cpp', 'C++', 'text/x-c++src', 'main.cpp', 'g++ -std={std} -O2 main.cpp && ./main',
     '#include <iostream>\nusing namespace std;\n\nint main() {\n    int a, b;\n    cin >> a >> b;\n'
     '    cout << "Yig\'indi: " << a + b << endl;\n    return 0;\n}\n'),
    ('java', 'Java', 'text/x-java', 'Solution.java', 'javac Solution.java && java Solution',
     'import java.util.Scanner;\n\npublic class Solution {\n    public static void main(String[] args) {\n'
     '        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt(), b = sc.nextInt();\n'
     '        System.out.println("Yig\'indi: " + (a + b));\n    }\n}\n'),
    ('sql', 'SQL · SQLite', 'text/x-sql', 'query.sql', 'sqlite3 namuna.db < query.sql',
     "-- Namunaviy bazadagi jadvallar bilan ishlang yoki o'zingiz yarating\n"
     "SELECT name FROM sqlite_master WHERE type = 'table';\n"),
]
_LANG_CODES = {row[0] for row in TERMINAL_LANGUAGES}


@login_required
@ensure_csrf_cookie
def terminal_view(request):
    languages = []
    for code, name, mode, fname, cmd, sample in TERMINAL_LANGUAGES:
        available = runtime_available(code)
        version = runtime_version(code) if available else ''
        label = name
        if code == 'cpp':
            label = f"C++{cpp_standard().split('++')[-1]}" + (f" · GCC {version}" if version else '')
        elif version:
            label = f"{name} {version}"
        languages.append({
            'code': code, 'name': label, 'mode': mode, 'file': fname,
            'cmd': cmd.replace('{std}', cpp_standard()), 'sample': sample, 'available': available,
        })
    initial = request.GET.get('til', '')
    if initial not in _LANG_CODES:
        initial = next((l['code'] for l in languages if l['available']), 'python')
    return render(request, 'sandbox/terminal.html', {
        'languages': languages, 'initial_lang': initial,
        'max_code_chars': MAX_CODE_CHARS, 'max_stdin_chars': MAX_STDIN_CHARS,
        'timeout_seconds': getattr(settings, 'EXECUTION_TIMEOUT_SECONDS', 4),
    })


@login_required
@require_POST
def terminal_run_api(request):
    user = request.user
    limit = getattr(settings, 'CODE_RUN_RATE_LIMIT', 20)
    if not throttle.hit('terminal-run', str(user.pk), limit, 60):
        wait = throttle.retry_after('terminal-run', str(user.pk), 60)
        return JsonResponse({'ok': False, 'error': f"Juda ko'p ishga tushirish. {wait} soniyadan keyin urinib ko'ring."},
                            status=429)
    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': "So'rov formati noto'g'ri (JSON kutilgan)."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({'ok': False, 'error': "So'rov formati noto'g'ri."}, status=400)

    lang = normalize_lang(str(body.get('language', 'python')))
    code, stdin = body.get('code', ''), body.get('stdin', '')
    if lang not in _LANG_CODES:
        return JsonResponse({'ok': False, 'error': "Bu til qo'llab-quvvatlanmaydi."}, status=400)
    if not isinstance(code, str) or not isinstance(stdin, str):
        return JsonResponse({'ok': False, 'error': "Kod va kirish matn bo'lishi kerak."}, status=400)
    if not code.strip():
        return JsonResponse({'ok': False, 'error': "Kod bo'sh."}, status=400)
    if len(code) > MAX_CODE_CHARS:
        return JsonResponse({'ok': False, 'error': f"Kod juda uzun (maksimal {MAX_CODE_CHARS} belgi)."}, status=400)
    if len(stdin) > MAX_STDIN_CHARS:
        return JsonResponse({'ok': False, 'error': f"Kirish juda uzun (maksimal {MAX_STDIN_CHARS} belgi)."}, status=400)

    res = run_code(lang, code, stdin)
    data = {
        'ok': True,
        'status': res.status,
        'stdout': res.stdout or '',
        'stderr': res.stderr or '',
        'error': res.error_message or '',
        'compiler_output': res.compiler_output or '',
        'time_ms': res.execution_time_ms or 0,
    }
    if lang == 'sql':
        data['columns'] = [str(c) for c in (res.table_columns or [])]
        data['rows'] = [[('NULL' if c is None else str(c)) for c in row] for row in (res.table_rows or [])]
    return JsonResponse(data)
