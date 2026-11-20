import hashlib
import hmac
import json
from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.tests import signed_in_client
from apps.projects.models import Environment, Project
from apps.servers.executor import CommandError, SimulatedExecutor
from apps.servers.models import Server
from config.testing import OrbitTestCase as TestCase

from .models import Deployment, LogLine, Step
from .services import create_deployment


class FailingOnce(SimulatedExecutor):
    """Fails the first command containing `needle`, then behaves (a release that fails, a rollback that works)."""

    failed = False

    def __init__(self, server, needle):
        super().__init__(server)
        self.needle = needle

    def run(self, command, **kwargs):
        if self.needle in command and not FailingOnce.failed:
            FailingOnce.failed = True
            raise CommandError("The command exited with code 1.", exit_code=1)
        return super().run(command, **kwargs)


class PipelineTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("d@example.com", "a-long-password-1", role=Role.ADMIN)
        self.server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9")
        self.project = Project(name="App", slug="app", repo_url="https://github.com/me/app", template="django-next", compose_files=["docker-compose.yml", "docker-compose.prod.yml"])
        self.project.rotate_hook_secrets()
        self.project.save()
        from apps.projects.templates import default_services

        self.env = Environment.objects.create(project=self.project, name="Production", slug="production", server=self.server, domain="app.example.com", services=default_services("django-next"))

    def test_a_deployment_runs_every_step_and_goes_live(self):
        d = create_deployment(self.env, trigger="manual", actor=self.user)
        d.refresh_from_db()
        self.assertEqual(d.status, Deployment.Status.SUCCEEDED, d.error)
        statuses = dict(Step.objects.filter(deployment=d).values_list("key", "status"))
        self.assertEqual(statuses["build"], "succeeded")
        self.assertEqual(statuses["backup"], "skipped")  # first deployment: no data yet
        self.assertEqual(statuses["test"], "skipped")
        self.assertTrue(LogLine.objects.filter(deployment=d, text__contains="Built").exists())
        self.env.refresh_from_db()
        self.assertEqual(self.env.status, Environment.Status.LIVE)

    def test_a_failed_build_leaves_the_live_version_alone(self):
        first = create_deployment(self.env, trigger="manual", actor=self.user)
        with mock.patch("apps.deployments.runner.connect", lambda s: SimulatedExecutor(s, fail_on="build --pull")):
            second = create_deployment(self.env, trigger="manual", actor=self.user)
        second.refresh_from_db()
        self.assertEqual(second.status, Deployment.Status.FAILED)
        self.env.refresh_from_db()
        self.assertEqual(self.env.status, Environment.Status.LIVE)
        self.assertEqual(self.env.current_deployment_id, first.id)

    def test_a_failed_release_rolls_back(self):
        first = create_deployment(self.env, trigger="manual", actor=self.user)
        first.refresh_from_db()
        FailingOnce.failed = False
        with mock.patch("apps.deployments.runner.connect", lambda s: FailingOnce(s, "up -d --remove-orphans")):
            second = create_deployment(self.env, trigger="manual", actor=self.user, sha="b" * 40)
        second.refresh_from_db()
        self.assertEqual(second.status, Deployment.Status.ROLLED_BACK, second.error)
        self.assertEqual(second.previous_sha, first.commit_sha)
        self.assertEqual(Step.objects.get(deployment=second, key="rollback").status, "succeeded")
        self.env.refresh_from_db()
        self.assertEqual(self.env.current_deployment_id, first.id)
        self.assertEqual(self.env.status, Environment.Status.LIVE)

    def test_waiting_deployments_start_when_the_server_is_ready(self):
        self.server.status = Server.Status.BOOTSTRAPPING
        self.server.save()
        d = create_deployment(self.env, trigger="manual", actor=self.user)
        self.assertEqual(d.status, Deployment.Status.WAITING)
        from apps.servers.services import mark_ready

        mark_ready(self.server)
        d.refresh_from_db()
        self.assertEqual(d.status, Deployment.Status.SUCCEEDED)

    def test_github_push_webhook_requires_a_valid_signature(self):
        body = json.dumps({"ref": "refs/heads/main", "after": "c" * 40, "head_commit": {"message": "Fix\n\nbody", "author": {"name": "Me"}}}).encode()
        client = APIClient()
        bad = client.post(f"/api/v1/hooks/git/{self.project.id}/", body, content_type="application/json", HTTP_X_GITHUB_EVENT="push", HTTP_X_HUB_SIGNATURE_256="sha256=00")
        self.assertEqual(bad.status_code, 401)
        signature = "sha256=" + hmac.new(self.project.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        ok = client.post(f"/api/v1/hooks/git/{self.project.id}/", body, content_type="application/json", HTTP_X_GITHUB_EVENT="push", HTTP_X_HUB_SIGNATURE_256=signature)
        self.assertEqual(ok.status_code, 200, ok.content)
        d = Deployment.objects.get(environment=self.env)
        self.assertEqual((d.trigger, d.commit_sha, d.commit_message, d.status), ("push", "c" * 40, "Fix", "succeeded"))

    def test_ci_deploy_hook_and_status(self):
        client = APIClient()
        self.assertEqual(client.post("/api/v1/hooks/deploy/wrong-token", {"environment": "production"}, format="json").status_code, 404)
        response = client.post(f"/api/v1/hooks/deploy/{self.project.deploy_hook_token}", {"environment": "production", "sha": "d" * 40}, format="json")
        self.assertEqual(response.status_code, 201)
        status = client.get(f"/api/v1/hooks/deploy/{self.project.deploy_hook_token}/status/{response.json()['id']}/").json()
        self.assertEqual(status["status"], "succeeded")

    def test_manual_deploy_is_blocked_by_preflight_placeholders(self):
        self.env.variables.create(key="CLERK_SECRET_KEY", value="REPLACE_me")
        client = signed_in_client(self.user)
        response = client.post(f"/api/v1/environments/{self.env.id}/deploy/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "preflight_failed")

    def test_service_logs_from_a_demo_server(self):
        create_deployment(self.env, trigger="manual", actor=self.user)
        client = signed_in_client(self.user)
        lines = client.get(f"/api/v1/environments/{self.env.id}/logs/?service=backend&tail=20").json()["lines"]
        self.assertEqual(len(lines), 20)


class PromotionTests(TestCase):
    def setUp(self):
        from apps.projects.models import Variable
        from apps.projects.templates import default_services

        self.admin = User.objects.create_user("a@example.com", "a-long-password-1", role=Role.ADMIN)
        self.dev = User.objects.create_user("v@example.com", "a-long-password-1", role=Role.DEVELOPER)
        self.server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9")
        self.project = Project(name="App", slug="app", repo_url="https://github.com/me/app", template="compose", compose_files=["docker-compose.yml"])
        self.project.rotate_hook_secrets()
        self.project.save()
        services = default_services("compose")
        self.staging = Environment.objects.create(project=self.project, name="Staging", slug="staging", kind="staging", branch="develop", server=self.server, domain="test.example.com", services=services)
        self.prod = Environment.objects.create(project=self.project, name="Production", slug="production", server=self.server, domain="app.example.com", services=services)
        for env in (self.staging, self.prod):
            Variable.objects.create(environment=env, key="DJANGO_SECRET_KEY", value=f"secret-{env.slug}", is_secret=True)
        self.tested = create_deployment(self.staging, trigger="manual", actor=self.admin, sha="a" * 40)
        self.tested.refresh_from_db()
        self.assertEqual(self.tested.status, Deployment.Status.SUCCEEDED, self.tested.error)

    def test_preview_shows_the_tested_version_and_the_gap(self):
        from apps.projects.models import Variable

        Variable.objects.create(environment=self.staging, key="NEW_API_KEY", value="x")
        r = signed_in_client(self.admin).get(f"/api/v1/environments/{self.prod.pk}/promotion/")
        self.assertEqual(r.status_code, 200, r.content)
        plan = r.json()["plan"]
        self.assertEqual(plan["source"]["id"], self.staging.pk)
        self.assertEqual(plan["version"]["commit_sha"], "a" * 40)
        self.assertIsNone(plan["live"])
        self.assertEqual(plan["missing_variables"], ["NEW_API_KEY"])
        self.assertEqual({w["code"] for w in plan["warnings"]}, {"missing_variables", "other_branch"})

    def test_promote_deploys_the_exact_commit_with_the_targets_own_variables(self):
        r = signed_in_client(self.admin).post(f"/api/v1/environments/{self.prod.pk}/promote/", {"source": self.staging.pk, "confirm": "production"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        d = Deployment.objects.get(pk=r.json()["id"])
        self.assertEqual((d.environment_id, d.trigger, d.commit_sha, d.promoted_from_id), (self.prod.pk, "promote", "a" * 40, self.tested.pk))
        self.assertEqual(d.status, Deployment.Status.SUCCEEDED, d.error)
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.current_deployment_id, d.pk)
        self.assertIn("secret-production", self.prod.as_env_file())
        self.assertEqual(r.json()["promoted_from"]["environment_name"], "Staging")
        again = signed_in_client(self.admin).post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "production"}, format="json")
        self.assertEqual(again.status_code, 409)

    def test_promote_refuses_missing_variables_unless_forced(self):
        from apps.projects.models import Variable

        Variable.objects.create(environment=self.staging, key="NEW_API_KEY", value="x")
        client = signed_in_client(self.admin)
        r = client.post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "production"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("NEW_API_KEY", r.json()["detail"] if "detail" in r.json() else str(r.json()))
        r = client.post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "production", "force": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)

    def test_production_needs_an_admin_and_a_confirmation(self):
        r = signed_in_client(self.dev).post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "production"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = signed_in_client(self.admin).post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "nope"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.prod.deployments.exists())

    def test_a_pinned_commit_is_fetched_by_sha_when_the_branch_lacks_it(self):
        seen = []

        class Recording(SimulatedExecutor):
            def run(self_, command, **kwargs):
                seen.append(command)
                return super().run(command, **kwargs)

        with mock.patch("apps.deployments.runner.connect", Recording):
            signed_in_client(self.admin).post(f"/api/v1/environments/{self.prod.pk}/promote/", {"confirm": "production"}, format="json")
        clone = next(c for c in seen if "git checkout" in c)
        self.assertIn(f"git fetch --quiet origin {'a' * 40}", clone)
