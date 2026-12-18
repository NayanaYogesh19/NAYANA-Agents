"""Celery + Redis worker application for asynchronous creative reviews and scheduled maintenance."""
from . import config, db

try:
    from celery import Celery
except ImportError:  # allows local runs when celery isn't installed
    Celery = None


def enabled():
    """True when Celery is installed and a Redis/broker URL is configured."""
    return bool(config.CELERY_BROKER_URL and Celery is not None)


def _make_celery():
    if Celery is None:
        return None
    broker = config.CELERY_BROKER_URL or "redis://localhost:6379/0"
    backend = config.CELERY_RESULT_BACKEND or broker
    app = Celery("creative_review", broker=broker, backend=backend)
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        beat_schedule={
            "reset-stale-busy-sessions": {
                "task": "creative_review.cleanup_stale_busy",
                "schedule": 900.0,
            },
        },
    )
    return app


celery_app = _make_celery()

if celery_app is not None:

    @celery_app.task(name="creative_review.run_review")
    def run_review_task(session_id: str):
        """Execute a creative review inside a Celery worker process."""
        from . import chat

        chat.execute_review(session_id, persist_progress=True)

    @celery_app.task(name="creative_review.cleanup_stale_busy")
    def cleanup_stale_busy():
        """Periodic job clearing any sessions stuck busy after a worker crash."""
        return db.reset_stale_busy()


def enqueue_review(session_id: str):
    """Dispatch the review task to Celery + Redis."""
    if not enabled():
        raise RuntimeError("Celery broker is not configured.")
    run_review_task.delay(session_id)
