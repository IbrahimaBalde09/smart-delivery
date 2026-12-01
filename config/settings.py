"""Configuration Django de Smart Delivery.

Toutes les valeurs sensibles ou dépendantes de l'environnement sont lues depuis
les variables d'environnement (ou un fichier `.env` à la racine du projet).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "django-insecure-dev-only-change-me")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
# Render fournit automatiquement le nom de domaine public du service.
RENDER_HOST = os.getenv("RENDER_EXTERNAL_HOSTNAME")
if RENDER_HOST:
    ALLOWED_HOSTS.append(RENDER_HOST)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_HOST}")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "apps.accounts",
    "apps.assistant",
    "apps.tracking",
    "apps.logistics",
    "apps.routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.AccessControlMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.routing.context_processors.navigation",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / os.getenv("SQLITE_PATH", "db.sqlite3"),
        # Les optimisations tournent dans un thread : on laisse SQLite attendre
        # le verrou plutôt que d'échouer immédiatement.
        "OPTIONS": {"timeout": 30},
    }
}
# En production : PostgreSQL via DATABASE_URL (fournie par Render).
if os.getenv("DATABASE_URL"):
    import dj_database_url

    DATABASES["default"] = dj_database_url.parse(
        os.environ["DATABASE_URL"], conn_max_age=600, conn_health_checks=True
    )

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "smart-delivery",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Connexion -----------------------------------------------------------------
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"
SESSION_COOKIE_AGE = 12 * 3600  # une journée de travail
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Preuves de livraison (signatures, photos) : hors du dossier public, servies
# uniquement par une vue qui vérifie les droits (données personnelles).
MEDIA_ROOT = BASE_DIR / os.getenv("MEDIA_DIR", "var/media")
MEDIA_URL = "/media/"
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["apps.accounts.permissions.IsPlannerOrAdmin"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

# --- Exécution des optimisations --------------------------------------------
# Si un broker Celery est configuré, les optimisations passent par Celery.
# Sinon elles tournent dans un thread d'arrière-plan du serveur web.
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "")
CELERY_TASK_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE

# Exécution synchrone (tests, scripts) : aucun thread ni Celery.
ROUTING_RUN_SYNC = env_bool("ROUTING_RUN_SYNC", False)

# --- Paramètres métier ------------------------------------------------------
ROUTING = {
    # Utilise le serveur OSRM pour les distances/temps routiers réels.
    "USE_OSRM": env_bool("ROUTING_USE_OSRM", True),
    "OSRM_URL": os.getenv("OSRM_URL", "https://router.project-osrm.org"),
    "OSRM_TIMEOUT": int(os.getenv("OSRM_TIMEOUT", "15")),
    # Repli sans OSRM : distance à vol d'oiseau × facteur de détour routier.
    "DETOUR_FACTOR": float(os.getenv("ROUTING_DETOUR_FACTOR", "1.35")),
    "FALLBACK_SPEED_KMH": float(os.getenv("ROUTING_FALLBACK_SPEED_KMH", "28")),
    "CO2_KG_PER_KM": float(os.getenv("ROUTING_CO2_KG_PER_KM", "0.21")),
    "DRIVER_COST_EUR_PER_HOUR": float(os.getenv("ROUTING_DRIVER_COST_EUR_PER_HOUR", "24")),
    "DEFAULT_TIME_LIMIT_S": int(os.getenv("ROUTING_TIME_LIMIT_S", "10")),
    "MONTE_CARLO_RUNS": int(os.getenv("ROUTING_MONTE_CARLO_RUNS", "400")),
}

# --- Assistant -------------------------------------------------------------------
# L'assistant répond hors ligne depuis sa base de connaissances. Option : questions
# libres par Claude (API Anthropic) quand la base ne suffit pas. Nécessite des
# identifiants Anthropic (ANTHROPIC_API_KEY ou profil « ant auth login »).
ASSISTANT_LLM_ENABLED = env_bool("ASSISTANT_LLM_ENABLED", False)
ASSISTANT_LLM_MODEL = os.getenv("ASSISTANT_LLM_MODEL", "claude-opus-5-5")

# --- IA ----------------------------------------------------------------------
ML_MODELS_DIR = BASE_DIR / os.getenv("ML_MODELS_DIR", "var/models")
# Prévisions de pluie Open-Meteo (gratuit, sans clé) pour les jours à venir.
WEATHER_ENABLED = env_bool("WEATHER_ENABLED", True)

# Fonds de carte Leaflet, essayés dans l'ordre : si l'un ne répond pas, la carte
# bascule automatiquement sur le suivant. Tous sont gratuits et sans clé.
#   1. Plan IGN (Géoplateforme de l'État, licence ouverte Etalab) : idéal en France ;
#   2. Esri World Light Gray : couverture mondiale ;
#   3. OpenStreetMap : en dernier recours (serveurs bénévoles, usage modéré).
# MAP_TILE_URL / MAP_TILE_ATTRIBUTION permettent d'imposer votre propre fournisseur.
MAP_TILE_PROVIDERS = [
    {
        "name": "Plan IGN",
        "url": (
            "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
            "&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png"
            "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
        ),
        "attribution": '&copy; <a href="https://www.ign.fr/">IGN</a> – Plan IGN',
        "maxZoom": 19,
    },
    {
        "name": "Esri",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Tiles &copy; Esri",
        "maxZoom": 16,
    },
    {
        "name": "OpenStreetMap",
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        "maxZoom": 19,
    },
]
if os.getenv("MAP_TILE_URL"):
    MAP_TILE_PROVIDERS = [{
        "name": "personnalisé",
        "url": os.getenv("MAP_TILE_URL"),
        "attribution": os.getenv("MAP_TILE_ATTRIBUTION", ""),
        "maxZoom": int(os.getenv("MAP_TILE_MAX_ZOOM", "19")),
    }] + MAP_TILE_PROVIDERS
# Les serveurs de tuiles exigent l'origine du site (en-tête Referer) ;
# Django ne l'envoie pas aux autres sites par défaut (« same-origin »).
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "[{levelname}] {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "apps": {"handlers": ["console"], "level": os.getenv("APP_LOG_LEVEL", "INFO")},
    },
}

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "86400"))
    SECURE_CONTENT_TYPE_NOSNIFF = True
