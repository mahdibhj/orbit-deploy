import os

from celery import Celery
from celery.signals import task_postrun

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@task_postrun.connect
def _reset_query_log_after_each_task(**kwargs):
    """Tasks never go through the request cycle, so nothing clears `connection.queries` between them. No-op without DEBUG."""
    from django.db import reset_queries

    reset_queries()
