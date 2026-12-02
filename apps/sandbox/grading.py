"""
Baholash mantiqi (Grading engine).

Laboratoriya masalalari va kodli vazifalar uchun yagona tekshiruv:
- Har bir til uchun kodni bajarish (`run_code`).
- Test keyslar bo'yicha baholash (`grade_against_tests`): Run - faqat ochiq testlar,
  Submit - barcha (ochiq + yashirin) testlar.
- Masala formatlari: kod yozish / xatoni top / bo'shliqni to'ldir (kod + testlar),
  natijani ayt, test (variantlar), tartibga sol, test yozing.
- Etalon yechimni testlarga qarshi tekshirish va kutilgan natijalarni avtomatik to'ldirish
  (admin panel uchun).

Muhim qoidalar:
- Testlari yo'q masala hech qachon "qabul qilindi" deb baholanmaydi.
- Talaba kodi va o'qituvchi etaloni HECH QACHON bitta jarayonda ishlamaydi.
- Ijro muhiti yo'q bo'lsa natija `runtime_unavailable` - soxta "simulyatsiya" yo'q.
"""
import random
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from .runner import (
    ExecutionResult, run_python_code, run_cpp_code, run_java_code, run_go_code,
    run_javascript_code, run_sql_query, normalize_text, compare_sql_results,
    validate_python_code_structure, parse_stdin_to_args, sql_rows_to_text, MAX_CODE_CHARS,
)

BLANK_MARKER = '___'
MUTANT_SEPARATOR_RE = re.compile(r'^\s*#\s*-{3,}\s*$', re.MULTILINE)

CODE_FORMATS = ('code_writing', 'find_bug', 'fill_blank')
ANSWER_FORMATS = ('predict_output', 'multiple_choice', 'reorder')


@dataclass
class TestSpec:
    stdin: str
    expected: str
    is_hidden: bool = False


def normalize_lang(code: Optional[str]) -> str:
    code = (code or 'python').strip().lower()
    return {'js': 'javascript', 'node': 'javascript', 'c++': 'cpp', 'golang': 'go'}.get(code, code)


def run_code(lang: str, code: str, stdin: str = "", *, function_name: str = "") -> ExecutionResult:
    """Bitta kodni bitta kirish bilan bajaradi."""
    lang = normalize_lang(lang)
    if len(code or '') > MAX_CODE_CHARS:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"Kod hajmi juda katta (maksimal {MAX_CODE_CHARS} belgi).")
    if lang == 'python':
        if function_name:
            return run_python_code(code, function_name=function_name,
                                   function_args=parse_stdin_to_args(stdin))
        return run_python_code(code, stdin_data=stdin)
    if lang == 'cpp':
        return run_cpp_code(code, stdin_data=stdin)
    if lang == 'java':
        return run_java_code(code, stdin_data=stdin)
    if lang == 'go':
        return run_go_code(code, stdin_data=stdin)
    if lang == 'javascript':
        return run_javascript_code(code, stdin_data=stdin)
    if lang == 'sql':
        return run_sql_query(code)
    return ExecutionResult(status="runtime_unavailable", is_passed=False,
                           error_message=f"'{lang}' dasturlash tili uchun ijro muhiti mavjud emas.")


def _result_output(lang: str, res: ExecutionResult) -> str:
    if normalize_lang(lang) == 'sql':
        return sql_rows_to_text(res.table_rows)
    return res.stdout


def _outputs_match(lang: str, res: ExecutionResult, expected: str, sql_check_order: bool) -> bool:
    if res.status != 'accepted':
        return False
    if normalize_lang(lang) == 'sql':
        return compare_sql_results(res.table_columns, res.table_rows, expected, check_order=sql_check_order)
    return normalize_text(res.stdout) == normalize_text(expected)


def _empty_result(status: str, message: str, total: int = 0, **extra) -> Dict[str, Any]:
    data = {
        'status': status, 'is_passed': False, 'error_message': message,
        'passed_count': 0, 'total_count': total, 'execution_time_ms': 0,
        'compiler_output': '', 'stdout': '', 'stderr': '',
        'table_columns': [], 'table_rows': [], 'details': [],
    }
    data.update(extra)
    return data


def static_checks(lang: str, code: str, *, function_name: str = "", forbidden: str = "",
                  reference: str = "", task_format: str = "") -> Optional[str]:
    """Kod ishga tushirilishidan oldingi tekshiruvlar. Xato bo'lsa xabar qaytaradi."""
    if not (code or '').strip():
        return "Kod bo'sh bo'lishi mumkin emas."
    if task_format == 'fill_blank' and BLANK_MARKER in code:
        return f"Kodda hali to'ldirilmagan joy bor: «{BLANK_MARKER}» belgisini kerakli kod bilan almashtiring."
    lang = normalize_lang(lang)
    if lang == 'python' and (function_name or forbidden):
        return validate_python_code_structure(
            code=code, required_function_name=function_name,
            forbidden_constructs=forbidden, reference_solution=reference if function_name else "",
        )
    if forbidden and lang != 'python':
        for word in [w.strip() for w in forbidden.split(',') if w.strip()]:
            if re.search(r'\b' + re.escape(word) + r'\b', code):
                return f"Taqiqlangan konstruksiyadan foydalanildi: «{word}». Masala shartiga binoan o'zingiz yozing."
    return None


def grade_against_tests(lang: str, code: str, tests: Sequence[TestSpec], *, is_submit: bool,
                        custom_stdin: str = "", function_name: str = "", forbidden: str = "",
                        reference: str = "", sql_check_order: bool = False,
                        task_format: str = "code_writing") -> Dict[str, Any]:
    lang = normalize_lang(lang)
    tests = list(tests)

    struct_err = static_checks(lang, code, function_name=function_name, forbidden=forbidden,
                               reference=reference, task_format=task_format)
    if struct_err:
        return _empty_result('wrong_answer', struct_err, total=len(tests) or 1, stderr=struct_err,
                             details=[{'test_idx': 1, 'is_hidden': False, 'passed': False, 'stdin': '',
                                       'expected': '', 'actual_stdout': '', 'actual_stderr': struct_err,
                                       'error_message': struct_err, 'status': 'wrong_answer'}])

    # "Yuritish" maxsus kirish bilan: faqat natijani ko'rsatadi, baho qo'ymaydi
    if not is_submit and (custom_stdin or '').strip():
        res = run_code(lang, code, custom_stdin, function_name=function_name)
        if res.status == 'runtime_unavailable':
            return _empty_result('runtime_unavailable', res.error_message, total=1)
        return {
            'status': res.status, 'is_passed': False, 'is_custom_run': True,
            'passed_count': 0, 'total_count': 0,
            'execution_time_ms': res.execution_time_ms, 'compiler_output': res.compiler_output,
            'stdout': res.stdout, 'stderr': res.stderr,
            'table_columns': res.table_columns, 'table_rows': res.table_rows,
            'error_message': res.error_message,
            'details': [{'test_idx': 1, 'is_hidden': False, 'passed': None, 'stdin': custom_stdin,
                         'expected': "(maxsus kiritish — kutilgan natija yo'q)",
                         'actual_stdout': res.stdout or sql_rows_to_text(res.table_rows),
                         'actual_stderr': res.stderr, 'error_message': res.error_message,
                         'status': res.status}],
        }

    target = tests if is_submit else [t for t in tests if not t.is_hidden]
    if not target:
        if not tests:
            msg = ("Bu masalaga hali test keyslar kiritilmagan, shuning uchun uni avtomatik tekshirib bo'lmaydi. "
                   "O'qituvchiga xabar bering.")
            if not is_submit:
                res = run_code(lang, code, "", function_name=function_name)
                return {
                    'status': res.status, 'is_passed': False, 'is_custom_run': True,
                    'passed_count': 0, 'total_count': 0, 'execution_time_ms': res.execution_time_ms,
                    'compiler_output': res.compiler_output, 'stdout': res.stdout, 'stderr': res.stderr,
                    'table_columns': res.table_columns, 'table_rows': res.table_rows,
                    'error_message': res.error_message or msg, 'details': [],
                }
            return _empty_result('no_tests', msg)
        # Barcha testlar yashirin: Run uchun birinchisini ochiq namunasiz ishlatamiz
        target = tests[:1]

    details = []
    total_time = 0
    final_status = 'accepted'
    compiler_out = ''
    for idx, tc in enumerate(target, start=1):
        res = run_code(lang, code, tc.stdin, function_name=function_name)
        if res.status == 'runtime_unavailable':
            return _empty_result('runtime_unavailable', res.error_message, total=len(target))
        if res.compiler_output:
            compiler_out = res.compiler_output
        passed = _outputs_match(lang, res, tc.expected, sql_check_order)
        total_time += res.execution_time_ms
        status = res.status if res.status != 'accepted' else ('accepted' if passed else 'wrong_answer')
        if not passed and final_status == 'accepted':
            final_status = status
        hidden = tc.is_hidden and is_submit
        details.append({
            'test_idx': idx,
            'is_hidden': hidden,
            'passed': passed,
            'stdin': "[Yashirin test]" if hidden else tc.stdin,
            'expected': "[Yashirin natija]" if hidden else tc.expected,
            'actual_stdout': "" if hidden else _result_output(lang, res),
            'actual_stderr': "" if hidden else res.stderr,
            'compiler_output': res.compiler_output,
            'table_columns': [] if hidden else res.table_columns,
            'table_rows': [] if hidden else res.table_rows,
            'error_message': res.error_message,
            'status': status,
        })
        # Kompilyatsiya xatosi barcha testlarda bir xil - qolganlarini bajarish shart emas
        if res.status == 'compilation_error':
            break

    passed_count = sum(1 for d in details if d['passed'])
    all_passed = passed_count == len(target) and len(details) == len(target)
    primary = next((d for d in details if not d['passed']), details[0] if details else {})
    return {
        'status': 'accepted' if all_passed else final_status,
        'is_passed': all_passed,
        'passed_count': passed_count,
        'total_count': len(target),
        'execution_time_ms': total_time,
        'compiler_output': compiler_out,
        'stdout': primary.get('actual_stdout', ''),
        'stderr': primary.get('actual_stderr', ''),
        'table_columns': primary.get('table_columns', []),
        'table_rows': primary.get('table_rows', []),
        'error_message': primary.get('error_message', '') if not all_passed else '',
        'details': details,
    }


# -------------------------------------------------------------
# Laboratoriya masalasi formatlari
# -------------------------------------------------------------
def task_tests(task) -> List[TestSpec]:
    return [TestSpec(stdin=tc.stdin or '', expected=tc.expected_output or '', is_hidden=tc.is_hidden)
            for tc in task.test_cases.all().order_by('order', 'id')]


def split_mutants(raw: str) -> List[str]:
    return [m.strip('\n') for m in MUTANT_SEPARATOR_RE.split(raw or '') if m.strip()]


def parse_choice_options(raw: str) -> List[str]:
    return [line.strip() for line in (raw or '').replace('\r\n', '\n').split('\n') if line.strip()]


def parse_correct_choices(raw: str) -> List[int]:
    nums = []
    for part in re.split(r'[,\s;]+', raw or ''):
        if part.strip().isdigit():
            nums.append(int(part.strip()))
    return sorted(set(nums))


def reorder_lines(task) -> List[str]:
    return [l for l in (task.sample_solution or '').replace('\r\n', '\n').split('\n') if l.strip()]


def shuffled_reorder_lines(task, seed: Any) -> List[Dict[str, Any]]:
    lines = reorder_lines(task)
    indexed = list(enumerate(lines))
    rnd = random.Random(f"{task.pk}-{seed}")
    for _ in range(5):
        rnd.shuffle(indexed)
        if len(indexed) < 2 or [i for i, _ in indexed] != list(range(len(indexed))):
            break
    return [{'id': i, 'text': text} for i, text in indexed]


def expected_predict_output(task) -> str:
    first = task.test_cases.all().order_by('order', 'id').first()
    return first.expected_output if first else ''


def _answer_result(passed: bool, message: str, **extra) -> Dict[str, Any]:
    data = _empty_result('accepted' if passed else 'wrong_answer', '' if passed else message,
                         total=1, passed_count=1 if passed else 0)
    data['is_passed'] = passed
    data['feedback'] = message
    data.update(extra)
    return data


def grade_answer_task(task, answer: Any) -> Dict[str, Any]:
    """Kod bajarilmaydigan formatlar: natijani ayt, test (variantlar), tartibga sol."""
    fmt = task.task_format
    if fmt == 'predict_output':
        expected = expected_predict_output(task)
        if not expected.strip():
            return _empty_result('no_tests', "O'qituvchi bu masala uchun to'g'ri javobni hali kiritmagan.")
        given = str(answer or '')
        if not given.strip():
            return _empty_result('wrong_answer', "Javob bo'sh. Kod nima chiqarishini yozing.", total=1)
        ok = normalize_text(given) == normalize_text(expected)
        return _answer_result(ok, "To'g'ri! Kod aynan shuni chiqaradi." if ok else
                              "Noto'g'ri. Kodni qatorma-qator qayta o'qib chiqing: har bir print alohida qatorda.",
                              stdout=given)
    if fmt == 'multiple_choice':
        options = parse_choice_options(task.choice_options)
        correct = parse_correct_choices(task.correct_choices)
        if not options or not correct:
            return _empty_result('no_tests', "O'qituvchi bu test uchun variantlar yoki to'g'ri javobni kiritmagan.")
        if isinstance(answer, (list, tuple)):
            picked = sorted({int(a) for a in answer if str(a).isdigit() and 1 <= int(a) <= len(options)})
        else:
            picked = parse_correct_choices(str(answer or ''))
        if not picked:
            return _empty_result('wrong_answer', "Kamida bitta variantni belgilang.", total=1)
        ok = picked == correct
        hint = "To'g'ri javob!" if ok else (
            "Noto'g'ri. " + ("Bir nechta to'g'ri javob bor — hammasini belgilang." if len(correct) > 1
                             else "Faqat bitta to'g'ri javob bor."))
        return _answer_result(ok, hint)
    if fmt == 'reorder':
        lines = reorder_lines(task)
        if len(lines) < 2:
            return _empty_result('no_tests', "O'qituvchi tartiblanadigan qatorlarni kiritmagan.")
        if not isinstance(answer, (list, tuple)):
            return _empty_result('wrong_answer', "Qatorlar tartibi yuborilmadi.", total=1)
        try:
            order = [int(x) for x in answer]
        except (TypeError, ValueError):
            return _empty_result('wrong_answer', "Qatorlar tartibi noto'g'ri formatda.", total=1)
        if sorted(order) != list(range(len(lines))):
            return _empty_result('wrong_answer', "Barcha qatorlar bir martadan ishlatilishi kerak.", total=1)
        assembled = "\n".join(lines[i] for i in order)
        tests = task_tests(task)
        if tests:
            graded = grade_against_tests(task.language.code, assembled, tests, is_submit=True,
                                         task_format='code_writing')
            graded['submitted_code'] = assembled
            return graded
        ok = order == list(range(len(lines)))
        return _answer_result(ok, "Ajoyib! Qatorlar to'g'ri tartibda." if ok else
                              "Tartib noto'g'ri. Qaysi o'zgaruvchi qachon kerak bo'lishini o'ylab ko'ring.",
                              submitted_code=assembled)
    return _empty_result('runtime_error', "Noma'lum masala formati.")


def grade_write_test_task(task, code: str, *, is_submit: bool) -> Dict[str, Any]:
    """
    'Test yozing' formati: talaba assert'lar yozadi.
    - To'g'ri implementatsiyada (etalon) testlar O'TISHI kerak;
    - har bir xato variantda (mutant) testlar YIQILISHI kerak.
    """
    if normalize_lang(task.language.code) != 'python':
        return _empty_result('runtime_unavailable', "'Test yozing' formati hozircha faqat Python uchun.")
    if not (code or '').strip():
        return _empty_result('wrong_answer', "Testlar bo'sh. Kamida bitta assert yozing.", total=1)
    if 'assert' not in code:
        return _empty_result('wrong_answer', "Har bir tekshiruvni `assert` bilan yozing.", total=1)
    reference = task.sample_solution or ''
    mutants = split_mutants(task.mutant_solutions)
    if not reference.strip() or not mutants:
        return _empty_result('no_tests', "O'qituvchi to'g'ri funksiya yoki xato variantlarni kiritmagan.")

    details = []
    ref_run = run_python_code(reference + "\n\n" + code)
    if ref_run.status == 'runtime_unavailable':
        return _empty_result('runtime_unavailable', ref_run.error_message)
    ref_ok = ref_run.status == 'accepted'
    details.append({'test_idx': 1, 'is_hidden': False, 'passed': ref_ok, 'stdin': "To'g'ri funksiya",
                    'expected': "Testlar o'tishi kerak", 'actual_stdout': ref_run.stdout,
                    'actual_stderr': ref_run.stderr if not ref_ok else '',
                    'error_message': '' if ref_ok else "Testlaringiz TO'G'RI funksiyada ham yiqildi — assert noto'g'ri yozilgan.",
                    'status': 'accepted' if ref_ok else 'wrong_answer'})
    targets = mutants if is_submit else mutants[:1]
    for i, mutant in enumerate(targets, start=2):
        run = run_python_code(mutant + "\n\n" + code)
        caught = run.status in ('runtime_error',) and 'AssertionError' in (run.stderr or '')
        details.append({'test_idx': i, 'is_hidden': is_submit, 'passed': caught,
                        'stdin': f"Xato variant #{i - 1}", 'expected': "Testlar yiqilishi kerak",
                        'actual_stdout': '', 'actual_stderr': '',
                        'error_message': '' if caught else f"Xato variant #{i - 1} testlaringizdan o'tib ketdi — yana tekshiruv qo'shing.",
                        'status': 'accepted' if caught else 'wrong_answer'})
    passed = sum(1 for d in details if d['passed'])
    ok = passed == len(details)
    first_fail = next((d for d in details if not d['passed']), None)
    return {
        'status': 'accepted' if ok else 'wrong_answer', 'is_passed': ok,
        'passed_count': passed, 'total_count': len(details),
        'execution_time_ms': ref_run.execution_time_ms, 'compiler_output': '',
        'stdout': ref_run.stdout, 'stderr': ref_run.stderr if not ref_ok else '',
        'table_columns': [], 'table_rows': [],
        'error_message': first_fail['error_message'] if first_fail else '',
        'details': details,
    }


def execute_task_code(task, code: str, is_submit: bool = False, custom_stdin: str = "") -> Dict[str, Any]:
    """Laboratoriya masalasini formatiga mos tekshiradi."""
    fmt = task.task_format or 'code_writing'
    if fmt == 'write_test':
        return grade_write_test_task(task, code, is_submit=is_submit)
    return grade_against_tests(
        task.language.code, code, task_tests(task), is_submit=is_submit, custom_stdin=custom_stdin,
        function_name=(task.required_function_name or '').strip(),
        forbidden=(task.forbidden_constructs or '').strip(),
        reference=task.sample_solution or '', sql_check_order=task.sql_check_order,
        task_format=fmt,
    )


# -------------------------------------------------------------
# Admin uchun: etalon yechimni tekshirish va natijalarni yaratish
# -------------------------------------------------------------
def reference_report(lang: str, reference: str, tests: Sequence[TestSpec], *, function_name: str = "",
                     sql_check_order: bool = False) -> Dict[str, Any]:
    """Etalon yechim har bir testdan o'tadimi - admin uchun hisobot."""
    rows = []
    for idx, tc in enumerate(tests, start=1):
        res = run_code(lang, reference, tc.stdin, function_name=function_name)
        rows.append({
            'idx': idx, 'stdin': tc.stdin, 'expected': tc.expected, 'is_hidden': tc.is_hidden,
            'actual': _result_output(lang, res) if res.status == 'accepted' else '',
            'status': res.status, 'error': res.error_message or res.stderr[-300:],
            'passed': _outputs_match(lang, res, tc.expected, sql_check_order),
        })
    unavailable = any(r['status'] == 'runtime_unavailable' for r in rows)
    return {'rows': rows, 'all_passed': bool(rows) and all(r['passed'] for r in rows),
            'unavailable': unavailable}


def generate_expected(lang: str, reference: str, stdin: str, *, function_name: str = "") -> ExecutionResult:
    return run_code(lang, reference, stdin, function_name=function_name)


def runtime_available(lang: str) -> bool:
    """Til uchun serverda ijro muhiti bormi (talabaga oldindan ko'rsatish uchun)."""
    from .runner import find_go_compiler, find_node_runtime, find_cpp_compiler, find_java_tools, native_runtimes_allowed
    lang = normalize_lang(lang)
    if lang in ('python', 'sql'):
        return True
    if lang == 'javascript':
        return bool(find_node_runtime())
    if lang == 'go':
        return bool(find_go_compiler())
    if lang == 'cpp':
        return native_runtimes_allowed() and bool(find_cpp_compiler())
    if lang == 'java':
        return native_runtimes_allowed() and all(find_java_tools())
    return False
