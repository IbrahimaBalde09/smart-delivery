from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    verbose_name = "Comptes et rôles"

    def ready(self):
        from .roles import ensure_groups

        post_migrate.connect(ensure_groups, sender=self)
