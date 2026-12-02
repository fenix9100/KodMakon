"""
Django settings for PySphere University platform.
"""
from pathlib import Path
import os
import sys
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Add apps folder to sys.path
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / 'apps'))

# Load environment variables
load_dotenv(BASE_DIR / '.env')

from django.core.exceptions import ImproperlyConfigured

SECRET_KEY = os.getenv('SECRET_KEY', '').strip()
if not SECRET_KEY:
    raise ImproperlyConfigured("SECRET_KEY muhit o'zgaruvchisi (.env faylida) ko'rsatilmagan!")

DEBUG = os.getenv('DEBUG', 'False').strip().lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '127.0.0.1,localhost').split(',') if h.strip()]
if (DEBUG or 'test' in sys.argv) and 'testserver' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append('testserver')

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # University apps
    'apps.accounts',
    'apps.courses',
    'apps.laboratory',
    'apps.results',
    'apps.sandbox',
    'apps.importer',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'apps.accounts.locale_middleware.CookieLocaleMiddleware',
    'apps.accounts.middleware.DailyActivityMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.accounts.context_processors.user_learning_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database configuration
USE_SQLITE = os.getenv('USE_SQLITE', 'True') == 'True'

if USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'TEST': {
                'NAME': BASE_DIR / 'test_db.sqlite3',
            },
        }
    }
else:
    # Qat'iy PostgreSQL: agar xatolik yuz bersa, SQLite'ga yashirin o'tish mutlaqo man etilgan
    DATABASES = {
        'default': {
            'ENGINE': os.getenv('DB_ENGINE', 'django.db.backends.postgresql'),
            'NAME': os.getenv('DB_NAME', 'pysphere_db'),
            'USER': os.getenv('DB_USER', 'postgres'),
            'PASSWORD': os.getenv('DB_PASSWORD', 'postgres'),
            'HOST': os.getenv('DB_HOST', '127.0.0.1'),
            'PORT': os.getenv('DB_PORT', '5432'),
            'TEST': {
                'NAME': os.getenv('TEST_DB_NAME', 'pysphere_test_db'),
            },
        }
    }

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 6},
    },
]

# Internationalization
LANGUAGE_CODE = 'uz'
LANGUAGES = [('uz', "O'zbekcha")]
LOCALE_PATHS = [BASE_DIR / 'locale']
LANGUAGE_COOKIE_NAME = 'km_lang'
LANGUAGE_COOKIE_AGE = 60 * 60 * 24 * 365
LANGUAGE_COOKIE_SAMESITE = 'Lax'
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
ASSET_VERSION = '20261202-v6'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'accounts:cabinet'
LOGOUT_REDIRECT_URL = 'courses:catalog'

# Sayt nomi (brend) — bir joyda o'zgartiriladi, barcha sahifalarda ishlatiladi
SITE_NAME = os.getenv('SITE_NAME', 'KodMakon')
SITE_TAGLINE = os.getenv('SITE_TAGLINE', "Universitetning dasturlash va masofaviy ta'lim platformasi")

# Laboratory Sandbox & Account Settings
EXECUTION_TIMEOUT_SECONDS = int(os.getenv('EXECUTION_TIMEOUT_SECONDS', '4'))
MAX_MEMORY_MB = int(os.getenv('MAX_MEMORY_MB', '128'))
MAX_OUTPUT_BYTES = int(os.getenv('MAX_OUTPUT_BYTES', '65536'))
CPP_COMPILER_PATH = os.getenv('CPP_COMPILER_PATH', '')
CPP_STANDARD = os.getenv('CPP_STANDARD', 'c++23')
MAX_ACTIVE_DEVICES = int(os.getenv('MAX_ACTIVE_DEVICES', '2'))

# C++ va Java mashina kodini konteynersiz to'liq izolyatsiya qilib bo'lmaydi.
# Faqat ijro serveri Docker/VM ichida bo'lsa True qiling.
SANDBOX_ALLOW_NATIVE = os.getenv('SANDBOX_ALLOW_NATIVE', 'False').strip().lower() in ('true', '1', 'yes')
GO_COMPILER_PATH = os.getenv('GO_COMPILER_PATH', '')
NODE_RUNTIME_PATH = os.getenv('NODE_RUNTIME_PATH', '')

# So'rovlarni cheklash (brute-force va kod ijrosi spamiga qarshi)
LOGIN_RATE_LIMIT = int(os.getenv('LOGIN_RATE_LIMIT', '8'))          # 10 daqiqada urinishlar
CODE_RUN_RATE_LIMIT = int(os.getenv('CODE_RUN_RATE_LIMIT', '20'))   # 1 daqiqada Run/Submit

CACHES = {
    'default': {
        'BACKEND': os.getenv('CACHE_BACKEND', 'django.core.cache.backends.locmem.LocMemCache'),
        'LOCATION': os.getenv('CACHE_LOCATION', 'pysphere-default'),
    }
}

# Sessiya va cookie xavfsizligi
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = int(os.getenv('SESSION_COOKIE_AGE', str(60 * 60 * 24 * 14)))
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

if not DEBUG:
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'True').lower() in ('true', '1', 'yes')
    CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'False').lower() in ('true', '1', 'yes')
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '0'))
    if os.getenv('USE_X_FORWARDED_PROTO', 'False').lower() in ('true', '1', 'yes'):
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]

# Material yuklash va o'qish progressi sozlamalari
MAX_MATERIAL_FILE_SIZE_MB = int(os.getenv('MAX_MATERIAL_FILE_SIZE_MB', '50'))
MATERIAL_COMPLETION_THRESHOLD = int(os.getenv('MATERIAL_COMPLETION_THRESHOLD', '90'))
ALLOWED_MATERIAL_EXTENSIONS = {
    'pdf': {'.pdf'},
    'docx': {'.docx', '.doc'},
    'pptx': {'.pptx', '.ppt'},
    'html': {'.html', '.htm'},
    'video': {'.mp4', '.webm', '.ogg', '.mov'},
    'text': {'.txt', '.md'},
    'other': {'.zip', '.rar', '.7z', '.xlsx', '.xls', '.csv', '.txt', '.py', '.sql', '.cpp', '.java', '.go', '.json', '.pdf', '.docx', '.pptx'},
}
