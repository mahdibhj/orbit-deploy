from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.tests import signed_in_client
from apps.deployments.compose import overlay
from apps.deployments.services import create_deployment
from apps.projects.models import Environment, Project
from apps.projects.templates import default_services
from apps.servers.models import Server, ServerMetric
from config.testing import OrbitTestCase as TestCase

from .models import AutoscaleRule, ScalingEvent
from .services import evaluate


class ScalingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("a@example.com", "a-long-password-1", role=Role.ADMIN)
        self.server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9", vcpus=4, memory_gb=8)
        project = Project.objects.create(name="App", slug="app", template="django-next", compose_files=["docker-compose.yml"])
        self.env = Environment.objects.create(project=project, name="Production", slug="production", server=self.server, services=default_services("django-next"))
        create_deployment(self.env, trigger="manual", actor=self.user)
        self.env.refresh_from_db()
        self.client = signed_in_client(self.user)

    def replicas(self, name):
        self.env.refresh_from_db()
        return next(s["replicas"] for s in self.env.services if s["name"] == name)

    def test_stateful_services_are_never_scaled(self):
        response = self.client.post(f"/api/v1/environments/{self.env.id}/scaling/", {"service": "postgres", "replicas": 2}, format="json")
        self.assertEqual(response.json()["code"], "not_scalable")
        response = self.client.post(f"/api/v1/environments/{self.env.id}/scaling/", {"service": "celery-beat", "replicas": 2}, format="json")
        self.assertEqual(response.json()["code"], "not_scalable")

    def test_scaling_a_worker_by_hand(self):
        response = self.client.post(f"/api/v1/environments/{self.env.id}/scaling/", {"service": "celery", "replicas": 3}, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.replicas("celery"), 3)
        self.assertIn("container_name: !reset null", overlay(self.env.services))
        self.assertIn("replicas: 3", overlay(self.env.services))

    def _metrics(self, machine_cpu, per_copy, copies=1, minutes=5):
        now = timezone.now()
        for i in range(minutes):
            m = ServerMetric.objects.create(
                server=self.server, cpu_percent=machine_cpu, memory_percent=40, disk_percent=20,
                containers=[{"service": "backend", "project": self.env.compose_project_name, "cpu": per_copy, "mem": 5} for _ in range(copies)],
            )
            ServerMetric.objects.filter(pk=m.pk).update(created_at=now - timedelta(seconds=30 + i * 40))

    def test_autoscale_up_when_copies_are_busy_and_the_machine_has_room(self):
        rule = AutoscaleRule.objects.create(environment=self.env, service="backend", max_replicas=3, sustained_minutes=3)
        self._metrics(machine_cpu=50, per_copy=90)
        evaluate(rule)
        self.assertEqual(self.replicas("backend"), 2)

    def test_autoscale_recommends_a_resize_when_the_machine_is_saturated(self):
        rule = AutoscaleRule.objects.create(environment=self.env, service="backend", max_replicas=3, sustained_minutes=3)
        self._metrics(machine_cpu=95, per_copy=90)
        evaluate(rule)
        self.assertEqual(self.replicas("backend"), 1)
        self.assertTrue(ScalingEvent.objects.filter(kind="recommendation").exists())
