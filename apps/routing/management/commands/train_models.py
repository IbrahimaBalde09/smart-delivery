from django.core.management.base import BaseCommand

from apps.routing.ai.training import train_all


class Command(BaseCommand):
    help = "Entraîne (ou réentraîne) tous les modèles d'IA sur l'historique des livraisons."

    def handle(self, *args, **options):
        for name, result in train_all().items():
            self.stdout.write(f"{name:<12} {result}")
        self.stdout.write(self.style.SUCCESS("Modèles entraînés."))
