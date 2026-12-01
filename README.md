# Smart Delivery

Projet Django de gestion et d’optimisation intelligente de tournées de livraison.

## Stack
- Django
- Celery
- Redis
- OR-Tools

## Apps
- logistics : gestion métier (dépôts, véhicules, commandes)
- routing : optimisation et résultats

## Lancement rapide

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver