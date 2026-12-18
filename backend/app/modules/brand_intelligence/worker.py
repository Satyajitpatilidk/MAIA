from app.modules.research.worker import celery_app
from .jobs import run


@celery_app.task(name="brand.analysis_stage")
def stage(job_id, dispatch):
    # Return the worker slot before the next stage or human review.
    if run(job_id, dispatch):
        stage.apply_async(args=(job_id, dispatch), retry=False)
