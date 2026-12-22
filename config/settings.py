"""
Django settings for Ralfiz BMS project.
"""

from pathlib import Path
import os
from dotenv import load_dotenv
import dj_database_url

load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-2@4l&9k^0@l55-1bw0nnkz8l+z)chx+c)b^up(-8&_b@84m(wc')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv('DEBUG', 'True') == 'True'

ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# For Railway deployment
CSRF_TRUSTED_ORIGINS = os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if os.getenv('CSRF_TRUSTED_ORIGINS') else []


# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    # Third-party
    'rest_framework',
    'corsheaders',
    'drf_spectacular',
    'oauth2_provider',
    # Local apps
    'core',
    'licensing',
    'retailease',
    'crm',
    'employees',
    'gympro_licensing',
    'eduflow_licensing',
    'ralfpos_licensing',
    'shopmanager_licensing',
    'uat',
    'interiodesk',
    'client_portal',
    'pulse',
    'academy',
    'connector',
    'social',
    'website',
    'cards',
    'wishes',
    'notes',
    'doc_templates',
    'wallet',
    'bizpartners',
    'practice_projects',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # Whitenoise for static files
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'academy.middleware.StudentConfinementMiddleware',
    'employees.first_password.FirstPasswordMiddleware',
    'employees.middleware.StaffConfinementMiddleware',
    'social.middleware.SocialConfinementMiddleware',
    'client_portal.middleware.ClientConfinementMiddleware',
    'bizpartners.middleware.PartnerConfinementMiddleware',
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
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.company_settings',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# Use DATABASE_URL if available (Railway PostgreSQL), otherwise fallback to SQLite
DATABASE_URL = os.getenv('DATABASE_URL')

if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.config(default=DATABASE_URL, conn_max_age=600)
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
# The Notes app (noetsa_frontend/) is built by Vite into its dist/ folder with base
# /static/noetsa/; notes.views.spa serves its index.html. The Dockerfile builds it.
NOTES_FRONTEND_DIST = BASE_DIR / 'noetsa_frontend' / 'dist'
if NOTES_FRONTEND_DIST.exists():
    STATICFILES_DIRS.append(('noetsa', NOTES_FRONTEND_DIST))
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Whitenoise configuration for serving static files in production
# Use simpler storage that doesn't require manifest
STATICFILES_STORAGE = 'whitenoise.storage.CompressedStaticFilesStorage'

# Media files (Uploaded files)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.getenv('RAILWAY_VOLUME_MOUNT_PATH', str(BASE_DIR / 'media'))

# A Notes save sends the whole note as JSON (up to 5 MB, notes.serializers), which is
# over Django's 2.5 MB default.
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Login/Logout URLs
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# Messages framework
from django.contrib.messages import constants as messages
MESSAGE_TAGS = {
    messages.DEBUG: 'secondary',
    messages.INFO: 'info',
    messages.SUCCESS: 'success',
    messages.WARNING: 'warning',
    messages.ERROR: 'danger',
}

# Logging - output to console for Railway
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'employees': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

# License API settings
LICENSE_ADMIN_KEY = os.getenv('LICENSE_ADMIN_KEY', 'retailease-admin-secret')
RETAILEASE_WEBSITE_API_KEY = os.getenv('RETAILEASE_WEBSITE_API_KEY', 'retailease-website-secret')

# REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# Swagger / OpenAPI
SPECTACULAR_SETTINGS = {
    'TITLE': 'Ralfiz Employee Management API',
    'DESCRIPTION': 'REST APIs for employee mobile app - attendance, leave, work assignments, notifications',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'TAGS': [
        {'name': 'Auth', 'description': 'Authentication (JWT login, token refresh, password)'},
        {'name': 'Profile', 'description': 'Employee profile & face photo'},
        {'name': 'Attendance', 'description': 'Check-in/out with face, QR, location verification'},
        {'name': 'Leave', 'description': 'Leave requests and balance'},
        {'name': 'Work', 'description': 'Work assignments and status updates'},
        {'name': 'Notifications', 'description': 'Push notifications'},
        {'name': 'Admin', 'description': 'Admin endpoints for managing employees'},
        {'name': 'Certificates', 'description': 'Certificate generation and verification'},
        {'name': 'Client Portal', 'description': 'Client-facing APIs for project tracking, invoices, quotes, and communication'},
    ],
}

# JWT Settings
from datetime import timedelta
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),
    'ROTATE_REFRESH_TOKENS': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
    # Its own key so it can be rotated (and shared with ralfiz.com) without touching
    # SECRET_KEY, which also derives the credential-encryption key (core/fields.py).
    'SIGNING_KEY': os.getenv('JWT_SIGNING_KEY') or SECRET_KEY,
}

# CORS - allow mobile app
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOWED_ORIGINS = os.getenv('CORS_ALLOWED_ORIGINS', '').split(',') if os.getenv('CORS_ALLOWED_ORIGINS') else []

# Firebase (for push notifications)
FIREBASE_CREDENTIALS_PATH = os.getenv('FIREBASE_CREDENTIALS_PATH', '')

# Academy: read-only key for syncing lesson video links from a YouTube playlist.
YOUTUBE_API_KEY = os.getenv('YOUTUBE_API_KEY', '')

# PULSE command center
ANTHROPIC_API_KEY = os.getenv('ANTHROPIC_API_KEY', '')

# Practice projects: each intern gets a private repo in this GitHub organisation
# (needs GITHUB_TOKEN); GitHub Actions runs the tests, BMS reads the result.
PRACTICE_GITHUB_ORG = os.getenv('PRACTICE_GITHUB_ORG', 'Ralfiz-Technologies')
PRACTICE_AUTO_WEIGHT = 0.7  # final score = 70% auto tests + 30% mentor score
# Optional Fernet key for encrypted credential fields (core/fields.py); a key derived
# from SECRET_KEY is always tried too, so setting this later does not lose data.
CREDENTIAL_ENCRYPTION_KEY = os.getenv('CREDENTIAL_ENCRYPTION_KEY', '')
PULSE_MODEL = os.getenv('PULSE_MODEL', 'claude-opus-4-8')
# Social Hub: the model that drafts inbox replies (a person always sends them).
SOCIAL_AI_MODEL = os.getenv('SOCIAL_AI_MODEL', 'claude-opus-5-5')
AGREEMENT_AI_MODEL = os.getenv('AGREEMENT_AI_MODEL', 'claude-opus-5-5')
# HR: drafts the WhatsApp reply to a leave request (HR edits and sends it).
LEAVE_AI_MODEL = os.getenv('LEAVE_AI_MODEL', 'claude-opus-5-5')
FEE_PROOF_AI_MODEL = os.getenv('FEE_PROOF_AI_MODEL', 'claude-sonnet-5-5')
# Staff whose monthly casual leave is used up are shown this number to call instead of applying.
OFFICE_PHONE = os.getenv('OFFICE_PHONE', '9895663498')
# Social Hub > Website: ralfiz.com numbers from Google Analytics 4 and Search Console, read by a
# Google Cloud service account (key JSON, or base64 of it) that has Viewer access on both.
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv('GOOGLE_SERVICE_ACCOUNT_JSON', '')
WEBSITE_GA4_PROPERTY_ID = os.getenv('WEBSITE_GA4_PROPERTY_ID', '')        # the number, e.g. 512345678
WEBSITE_SEARCH_CONSOLE_SITE = os.getenv('WEBSITE_SEARCH_CONSOLE_SITE', '')  # e.g. https://ralfiz.com/
WEBSITE_LABEL = os.getenv('WEBSITE_LABEL', 'ralfiz.com')

# Embeddings for PULSE document search.
# Read but NOT yet used -- the RAG phase is not built. Anthropic has no
# embeddings endpoint, so this is a separate provider and a separate key.
VOYAGE_API_KEY = os.getenv('VOYAGE_API_KEY', '')
PULSE_EMBEDDING_MODEL = os.getenv('PULSE_EMBEDDING_MODEL', 'voyage-4')
# Must match the embedding model's output width (voyage models: 1024). The
# pgvector column is created at this dimension by pulse migration 0002.
PULSE_EMBEDDING_DIM = int(os.getenv('PULSE_EMBEDDING_DIM', '1024'))

# Weather via OpenWeather, surfaced through the PULSE get_weather tool.
OPENWEATHER_API_KEY = os.getenv('OPENWEATHER_API_KEY', '')
PULSE_WEATHER_CITY = os.getenv('PULSE_WEATHER_CITY', 'Kochi,IN')

# Claude connector (MCP server at /mcp + OAuth via django-oauth-toolkit).
# Railway terminates TLS at its proxy. Without this, request.is_secure() is
# False in production, so OAuth metadata would advertise http:// URLs and
# bearer tokens issued for https://.../mcp would fail the RFC 8707 audience check.
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    # Railway already redirects http -> https at its edge; these keep cookies off
    # plain http and tell browsers to stay on https. No includeSubDomains: other
    # subdomains are not ours to promise.
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', str(30 * 24 * 3600)))
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

OAUTH2_PROVIDER = {
    'SCOPES': {
        'bms:read': 'Read Ralfiz BMS data',
        'bms:write': 'Create and update Ralfiz BMS records',
    },
    'DEFAULT_SCOPES': ['bms:read', 'bms:write'],
    'ACCESS_TOKEN_EXPIRE_SECONDS': 60 * 60,
    'REFRESH_TOKEN_EXPIRE_SECONDS': 30 * 24 * 60 * 60,
    'ROTATE_REFRESH_TOKEN': True,
    'PKCE_REQUIRED': True,
    'COMPLIANT_BCP_RFC9700_PKCE_METHOD': True,      # S256 only
    'COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT': True,
    'COMPLIANT_BCP_RFC9700_PASSWORD_GRANT': True,
    'COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT': True,   # bearer header only, never ?access_token=
    'COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS': True,       # RFC 9207 iss on the redirect back
    'OAUTH2_RESPONSE_TYPES_SUPPORTED': ['code'],
    'OAUTH2_GRANT_TYPES_SUPPORTED': ['authorization_code', 'refresh_token'],
    'OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED': ['none', 'client_secret_post', 'client_secret_basic'],
    # Claude registers itself; connector.oauth limits who may register.
    'DCR_ENABLED': True,
    'DCR_REGISTRATION_PERMISSION_CLASSES': ('oauth2_provider.dcr.AllowAllDCRPermission',),
    'OAUTH2_PROTECTED_RESOURCE_NAME': 'Ralfiz BMS',
}

# Redirect URIs a self-registering client may use (plus any loopback URI).
CONNECTOR_REDIRECT_URIS = (
    'https://claude.ai/api/mcp/auth_callback',
    'https://claude.com/api/mcp/auth_callback',
)
# Browser origins allowed to call /mcp directly (server-side callers send none).
CONNECTOR_ALLOWED_ORIGIN_HOSTS = ('claude.ai', 'claude.com', 'localhost', '127.0.0.1')


# ---------------------------------------------------------------- Social Hub
# Fernet key that encrypts platform tokens at rest. Generate one with
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
SOCIAL_TOKEN_KEY = os.getenv('SOCIAL_TOKEN_KEY', '')
# 'auto' fakes a platform in DEBUG until its app keys are set; 'true'/'false' force it.
SOCIAL_FAKE_ADAPTERS = os.getenv('SOCIAL_FAKE_ADAPTERS', 'auto')
# Public origin platforms fetch media from and redirect back to after sign-in.
SOCIAL_PUBLIC_BASE_URL = os.getenv('SOCIAL_PUBLIC_BASE_URL', 'http://localhost:8000')
# Off: Claude drafts and submits; a person approves or schedules.
SOCIAL_MCP_AUTO_PUBLISH = os.getenv('SOCIAL_MCP_AUTO_PUBLISH', 'False') == 'True'
# X bills every API read, so its inbox and metrics are off unless switched on.
SOCIAL_X_READS = os.getenv('SOCIAL_X_READS', 'False') == 'True'

META_APP_ID = os.getenv('META_APP_ID', '')
META_APP_SECRET = os.getenv('META_APP_SECRET', '')
META_GRAPH_VERSION = os.getenv('META_GRAPH_VERSION', 'v23.0')
META_WEBHOOK_VERIFY_TOKEN = os.getenv('META_WEBHOOK_VERIFY_TOKEN', '')
# Facebook Login for Business configuration id for WhatsApp Embedded Signup (the Connect WhatsApp popup).
META_WHATSAPP_CONFIG_ID = os.getenv('META_WHATSAPP_CONFIG_ID', '')
# Optional: a separate Meta app (type Business) for WhatsApp. Blank = use META_APP_ID / META_APP_SECRET.
META_WHATSAPP_APP_ID = os.getenv('META_WHATSAPP_APP_ID', '')
META_WHATSAPP_APP_SECRET = os.getenv('META_WHATSAPP_APP_SECRET', '')
GOOGLE_OAUTH_CLIENT_ID = os.getenv('GOOGLE_OAUTH_CLIENT_ID', '')
GOOGLE_OAUTH_CLIENT_SECRET = os.getenv('GOOGLE_OAUTH_CLIENT_SECRET', '')
LINKEDIN_CLIENT_ID = os.getenv('LINKEDIN_CLIENT_ID', '')
LINKEDIN_CLIENT_SECRET = os.getenv('LINKEDIN_CLIENT_SECRET', '')
LINKEDIN_API_VERSION = os.getenv('LINKEDIN_API_VERSION', '202609')
X_CLIENT_ID = os.getenv('X_CLIENT_ID', '')
X_CLIENT_SECRET = os.getenv('X_CLIENT_SECRET', '')


# Every login (BMS, admin, staff portal, Academy, client portal, mobile JWT) goes
# through this backend, which locks a username or address after repeated failures.
AUTHENTICATION_BACKENDS = ['core.security.LockoutModelBackend']

# Shared by all server processes and kept across deploys (login lockouts, demo-form
# limits, portfolio feed). Table made by `createcachetable` in the start command.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache',
    }
}


# Django's admin lives at a private path set on the server (e.g. "rz-console-x7k2q/").
# Locally it stays at /admin/; in production with no ADMIN_PATH the admin is off,
# never silently back at the guessable /admin/.
ADMIN_PATH = os.getenv('ADMIN_PATH', 'admin/' if DEBUG else '').strip('/')
