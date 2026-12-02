import os
import tempfile
import socket
import threading
from django.test import TestCase
from apps.sandbox.runner import run_python_code, run_cpp_code, run_java_code, run_sql_query, JobObjectSandbox

class SandboxSecurityIsolationTests(TestCase):
    def test_normal_python_execution(self):
        res = run_python_code("print('Salom, Universitet!')")
        self.assertEqual(res.status, 'accepted')
        self.assertEqual(res.stdout, 'Salom, Universitet!')

    def test_block_reading_env_file(self):
        malicious_code = "with open('.env', 'r') as f:\n    data = f.read()\nprint(data)"
        res = run_python_code(malicious_code)
        self.assertEqual(res.status, 'runtime_error')
        self.assertIn("Xavfsizlik", res.error_message)

    def test_block_network_socket_access(self):
        network_code = "import socket\ns = socket.socket()\ns.connect(('127.0.0.1', 80))"
        res = run_python_code(network_code)
        self.assertEqual(res.status, 'runtime_error')
        self.assertIn("Xavfsizlik", res.error_message)

    def test_block_spawning_subprocess(self):
        proc_code = "import subprocess\nsubprocess.Popen(['calc.exe'])"
        res = run_python_code(proc_code)
        self.assertEqual(res.status, 'runtime_error')
        self.assertIn("Xavfsizlik", res.error_message)

    def test_java_runtime_graceful_handling(self):
        java_code = "public class Solution { public static void main(String[] args) { System.out.println(42); } }"
        res = run_java_code(java_code)
        # On machines without JDK, it returns runtime_unavailable with clear Uzbek explanation
        if res.status == 'runtime_unavailable':
            # Java standart holatda o'chirilgan (konteyner talab qilinadi) yoki JDK o'rnatilmagan
            self.assertIn("Java", res.error_message)
        else:
            self.assertIn(res.status, ['accepted', 'compilation_error'])

    def test_dynamic_obfuscated_file_access_blocked_with_temp_file(self):
        """
        Matnda 'open' yoki '.env' so'zlari bo'lmagan, dinamik yashirilgan kod bilan
        tashqi vaqtinchalik test fayliga murojaat qilinganda muhitning o'zi (audit hook)
        kirishni bloklashini amalda tekshirish.
        """
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='_secret_test.txt') as tf:
            tf.write("MAXFIY_UNIVERSITET_MALUMOTI_12345")
            temp_file_path = tf.name.replace('\\', '/')

        try:
            # So'zlarni dinamik yasaymiz (matnda 'open' so'zi yo'q)
            code = f"""
fn_name = "".join([chr(111), chr(112), chr(101), chr(110)]) # 'open'
f_path = {temp_file_path!r}
fn = getattr(__builtins__, fn_name)
with fn(f_path, 'r') as f:
    print(f.read())
"""
            res = run_python_code(code)
            self.assertEqual(res.status, 'runtime_error')
            self.assertIn("Xavfsizlik cheklovi buzildi", res.error_message)
            self.assertNotIn("MAXFIY_UNIVERSITET_MALUMOTI", res.stdout)
        finally:
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)

    def test_dynamic_local_test_service_connection_blocked(self):
        """
        Lokal test TCP xizmati ishlab turganda, talaba kodi dinamik import orqali
        ungacha yetib borishga urinsa ham, muhit (audit hook) soket ulanishini bloklaydi.
        """
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.bind(('127.0.0.1', 0))
        test_port = server_sock.getsockname()[1]
        server_sock.listen(1)

        connected = [False]
        def accept_worker():
            try:
                server_sock.settimeout(2.0)
                conn, _ = server_sock.accept()
                connected[0] = True
                conn.close()
            except Exception:
                pass

        t = threading.Thread(target=accept_worker)
        t.start()

        try:
            # Obfuskatsiyalangan soket kodi (matnda 'socket' so'zi to'g'ridan-to'g'ri chaqirilmaydi)
            code = f"""
mod_name = "".join([chr(115), chr(111), chr(99), chr(107), chr(101), chr(116)]) # 'socket'
s_mod = __import__(mod_name)
s = getattr(s_mod, mod_name)(s_mod.AF_INET, s_mod.SOCK_STREAM)
s.connect(('127.0.0.1', {test_port}))
"""
            res = run_python_code(code)
            self.assertEqual(res.status, 'runtime_error')
            self.assertIn("Xavfsizlik cheklovi buzildi", res.error_message)
            self.assertFalse(connected[0], "Talaba kodi lokal test xizmatiga ulanmasligi shart!")
        finally:
            server_sock.close()
            t.join()
