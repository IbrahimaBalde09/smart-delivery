"""Persistance des modèles entraînés : fichier joblib + fiche en base (métriques)."""

from __future__ import annotations

import logging
from pathlib import Path

import joblib
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

_memory: dict[str, tuple[float, dict]] = {}


def _path(name: str) -> Path:
    directory = Path(settings.ML_MODELS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{name}.joblib"


def save(name: str, title: str, artifact: dict, metrics: dict, details: dict, train_size: int, test_size: int):
    from apps.routing.models import MLModel

    path = _path(name)
    joblib.dump(artifact, path, compress=3)
    record, created = MLModel.objects.get_or_create(
        name=name, defaults={"title": title, "trained_at": timezone.now()}
    )
    record.title = title
    record.version = 1 if created else record.version + 1
    record.trained_at = timezone.now()
    record.train_size = train_size
    record.test_size = test_size
    record.metrics = metrics
    record.details = details
    record.save()
    _memory.pop(name, None)
    return record


def load(name: str) -> dict | None:
    """Charge un artefact (mis en cache mémoire tant que le fichier ne change pas)."""
    path = _path(name)
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    cached = _memory.get(name)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        artifact = joblib.load(path)
    except Exception as error:  # fichier corrompu ou version incompatible
        logger.warning("Modèle %s illisible : %s", name, error)
        return None
    _memory[name] = (mtime, artifact)
    return artifact


def is_ready(*names: str) -> bool:
    return all(_path(name).exists() for name in names)
