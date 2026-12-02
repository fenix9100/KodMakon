"""
Oddiy so'rov cheklagich (rate limiting) - Django cache asosida.
Production'da bir nechta worker bo'lsa, CACHES ni Redis/Memcached ga sozlang
(LocMemCache har bir jarayon uchun alohida hisoblaydi).
"""
import hashlib
import time

from django.core.cache import cache


def _key(scope: str, ident: str) -> str:
    digest = hashlib.sha256(ident.encode('utf-8', 'replace')).hexdigest()[:32]
    return f"throttle:{scope}:{digest}"


def hit(scope: str, ident: str, limit: int, window_seconds: int) -> bool:
    """So'rovni hisoblaydi. Limitdan oshgan bo'lsa False qaytaradi."""
    key = _key(scope, ident)
    now = time.time()
    data = cache.get(key) or []
    data = [t for t in data if now - t < window_seconds]
    if len(data) >= limit:
        cache.set(key, data, window_seconds)
        return False
    data.append(now)
    cache.set(key, data, window_seconds)
    return True


def retry_after(scope: str, ident: str, window_seconds: int) -> int:
    data = cache.get(_key(scope, ident)) or []
    if not data:
        return 0
    return max(1, int(window_seconds - (time.time() - min(data))))


def reset(scope: str, ident: str) -> None:
    cache.delete(_key(scope, ident))


def client_ip(request) -> str:
    return request.META.get('REMOTE_ADDR', '') or 'unknown'
