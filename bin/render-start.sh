#!/usr/bin/env bash
# Démarrage sur Render : migrations, préparation de la démo en arrière-plan, puis serveur web.
set -o errexit
python manage.py migrate --noinput
# La démo (données, IA, tournées du jour) se prépare en parallèle : le site répond tout de suite.
python manage.py ensure_demo &
# Un seul processus (512 Mo de RAM sur l'offre gratuite), plusieurs threads.
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 120
