from unittest import mock

from django.test import TestCase


def _now(func, using=None, robust=False):
    func()


class OrbitTestCase(TestCase):
    """Tests run inside one transaction that never commits, so `transaction.on_commit` (how Orbit queues its Celery
    work only once the rows exist) would never fire. Here the callbacks run at once, and Celery runs eagerly: a test
    sees a deployment go from queued to live in a single call, in the order production follows.

    Patched for the whole class, so a test's own `setUp` needs no `super()` call."""

    @classmethod
    def setUpClass(cls):
        cls._on_commit = mock.patch("django.db.transaction.on_commit", _now)
        cls._on_commit.start()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._on_commit.stop()
