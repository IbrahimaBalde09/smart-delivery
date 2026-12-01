from celery import shared_task

from .models import OptimizationJob
from .services import run_optimization_job


@shared_task
def launch_optimization_job(job_id: int) -> None:
    job = OptimizationJob.objects.get(pk=job_id)
    run_optimization_job(job)