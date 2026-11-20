from apps.accounts.models import Role, User
from apps.accounts.tests import signed_in_client
from apps.deployments.services import create_deployment
from apps.projects.models import Environment, Project
from apps.projects.templates import default_services
from apps.servers.models import Server
from config.testing import OrbitTestCase as TestCase

from .models import Backup, Restore
from .services import default_policy


class BackupTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("a@example.com", "a-long-password-1", role=Role.ADMIN)
        server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9", vcpus=2, memory_gb=4)
        project = Project.objects.create(name="App", slug="app", template="django-next", compose_files=["docker-compose.yml"])
        self.env = Environment.objects.create(project=project, name="Production", slug="production", server=server, services=default_services("django-next"))
        self.env.variables.create(key="POSTGRES_USER", value="app")
        self.env.variables.create(key="POSTGRES_DB", value="app_db")
        default_policy(self.env)
        create_deployment(self.env, trigger="manual", actor=self.user)
        self.client = signed_in_client(self.user)

    def test_manual_backup_dumps_database_and_volumes(self):
        response = self.client.post(f"/api/v1/environments/{self.env.id}/backups/")
        self.assertEqual(response.status_code, 202)
        backup = Backup.objects.get(trigger="manual")
        self.assertEqual(backup.status, "succeeded", backup.error)
        self.assertEqual({f["kind"] for f in backup.files}, {"database", "volumes"})
        self.assertFalse(backup.offsite)
        self.assertIn("No off-site storage", backup.log)

    def test_second_deployment_takes_a_pre_deploy_backup(self):
        create_deployment(self.env, trigger="manual", actor=self.user)
        self.assertTrue(Backup.objects.filter(trigger="pre-deploy", status="succeeded").exists())

    def test_restore_needs_confirmation_and_takes_a_safety_backup(self):
        self.client.post(f"/api/v1/environments/{self.env.id}/backups/")
        backup = Backup.objects.get(trigger="manual")
        refused = self.client.post(f"/api/v1/backups/{backup.id}/restore/", {}, format="json")
        self.assertEqual(refused.json()["code"], "confirm_required")
        ok = self.client.post(f"/api/v1/backups/{backup.id}/restore/", {"confirm": "production"}, format="json")
        self.assertEqual(ok.status_code, 202)
        restore = Restore.objects.get()
        self.assertEqual(restore.status, "succeeded", restore.error)
        self.assertEqual(restore.safety_backup.trigger, "pre-restore")

    def test_policy_rejects_a_bad_cron(self):
        response = self.client.patch(f"/api/v1/environments/{self.env.id}/backup-policy/", {"schedule": "every day"}, format="json")
        self.assertEqual(response.status_code, 400)
        ok = self.client.patch(f"/api/v1/environments/{self.env.id}/backup-policy/", {"schedule": "0 */6 * * *", "retention_days": 30}, format="json")
        self.assertEqual(ok.json()["retention_days"], 30)
