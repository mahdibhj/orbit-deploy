"""Reference data end to end on the demo cloud: push (presigned uploads), publish, automatic sync, the deployment step."""

import json
from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.tests import signed_in_client
from apps.backups.models import StorageTarget
from apps.deployments.models import Deployment, Step
from apps.deployments.services import create_deployment
from apps.projects.models import Environment, Project
from apps.projects.templates import default_services
from apps.servers.executor import CommandError, SimulatedExecutor
from apps.servers.models import Server
from config.testing import OrbitTestCase as TestCase

from . import services
from .models import ReferenceRelease, ReferenceSync

SHA_A, SHA_B = "a" * 64, "b" * 64
MANIFEST = {"version": "de8c8769beb0d4e7", "models": [{"model": "catalog.storytemplate", "rows": [{}, {}]}],
            "files": {"platform/covers/x.png": {"sha256": SHA_A, "size": 10}, "assets/y/day.png": {"sha256": SHA_B, "size": 5}}}


class FakeStorage:
    """The two calls Orbit makes to object storage: list the blobs, read a manifest."""

    def __init__(self, blobs=(), manifest=MANIFEST):
        self.blobs, self.manifest = set(blobs), manifest

    def __enter__(self):
        self.patches = [
            mock.patch.object(services, "stored_blobs", lambda target, project: set(self.blobs)),
            mock.patch.object(services, "read_manifest", lambda target, key: self.manifest),
            mock.patch.object(services, "presign_put", lambda target, key: f"https://s3.example/{key}?sig=1"),
        ]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


class ReferenceDataTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("a@example.com", "a-long-password-1", role=Role.ADMIN)
        self.server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9", vcpus=2, memory_gb=4)
        self.project = Project.objects.create(name="Shop", slug="shop", template="django-next", compose_files=["docker-compose.yml"])
        self.env = Environment.objects.create(project=self.project, name="Production", slug="production", server=self.server,
                                              services=default_services("django-next"))
        StorageTarget.objects.create(name="OVH BHS", provider="ovh", endpoint_url="https://s3.bhs.io.cloud.ovh.net", region="bhs",
                                     bucket="orbit", access_key="ak", secret_key="sk")
        self.token = services.config_for(self.project).token
        self.hooks = APIClient()

    def deploy(self):
        return create_deployment(self.env, trigger="manual", actor=self.user)

    def push(self, storage):
        url = f"/api/v1/hooks/reference/{self.token}"
        prepared = self.hooks.post(f"{url}/blobs", {"blobs": [SHA_A, SHA_B], "version": MANIFEST["version"]}, format="json").json()
        storage.blobs.update(prepared["upload"])  # the script PUTs each one
        return self.hooks.post(f"{url}/releases", {"version": MANIFEST["version"], "note": "first catalog"}, format="json")

    # ------------------------------------------------------------------------------------------------------------------
    def test_push_uploads_only_what_storage_lacks(self):
        with FakeStorage(blobs={SHA_A}):
            response = self.hooks.post(f"/api/v1/hooks/reference/{self.token}/blobs", {"blobs": [SHA_A, SHA_B], "version": "de8c8769beb0d4e7"}, format="json")
        body = response.json()
        self.assertEqual(list(body["upload"]), [SHA_B])
        self.assertEqual(body["already_stored"], 1)
        self.assertIn("reference/shop/manifests/de8c8769beb0d4e7.json", body["manifest_upload"])
        self.assertIn("orbit/reference/shop/blobs/" + SHA_B, body["upload"][SHA_B])

    def test_a_wrong_token_is_not_found(self):
        response = self.hooks.post("/api/v1/hooks/reference/nope/blobs", {"blobs": []}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_publish_refuses_a_release_with_missing_files(self):
        with FakeStorage(blobs={SHA_A}):
            response = self.hooks.post(f"/api/v1/hooks/reference/{self.token}/releases", {"version": "de8c8769beb0d4e7"}, format="json")
        self.assertEqual(response.json()["code"], "missing_blobs")
        self.assertFalse(ReferenceRelease.objects.exists())

    def test_a_push_is_applied_at_once_to_a_deployed_environment(self):
        self.deploy()
        with FakeStorage() as storage:
            response = self.push(storage)
        self.assertEqual(response.status_code, 201, response.content)
        release = ReferenceRelease.objects.get()
        self.assertEqual((release.rows, release.files, release.size_bytes), (2, 2, 15))
        sync = ReferenceSync.objects.get(trigger="push")
        self.assertEqual(sync.status, "succeeded", sync.error)
        self.assertEqual(sync.result["version"], release.version)
        self.assertEqual(self.env.reference.applied, release)
        status = self.hooks.get(f"/api/v1/hooks/reference/{self.token}/releases/{release.id}/").json()
        self.assertEqual(status["syncs"][0]["status"], "succeeded")

    def test_a_never_deployed_environment_gets_it_at_its_first_deployment(self):
        with FakeStorage() as storage:
            self.push(storage)
            self.assertFalse(ReferenceSync.objects.exists())
            deployment = self.deploy()
        deployment.refresh_from_db()
        self.assertEqual(deployment.status, "succeeded", deployment.error)
        step = deployment.steps.get(key="reference")
        self.assertEqual(step.status, Step.Status.SUCCEEDED)
        self.assertEqual(ReferenceSync.objects.get().trigger, "deploy")
        # Already there: the next deployment skips the step.
        with FakeStorage():
            again = self.deploy()
        self.assertEqual(again.steps.get(key="reference").status, Step.Status.SKIPPED)

    def test_auto_off_leaves_the_environment_alone(self):
        self.deploy()
        services.env_state(self.env).__class__.objects.filter(environment=self.env).update(auto=False)
        with FakeStorage() as storage:
            self.push(storage)
            self.assertFalse(ReferenceSync.objects.exists())
            self.assertEqual(self.deploy().steps.get(key="reference").status, Step.Status.SKIPPED)

    def test_an_older_database_waits_for_the_next_deployment(self):
        self.deploy()
        failing = CommandError("The command exited with code 3.", exit_code=3, output='REFERENCE_RESULT {"error": "schema", "detail": "deploy the code first"}')
        original = SimulatedExecutor.run

        def run(self_, command, **kwargs):
            if "import_reference_data" in command:
                raise failing
            return original(self_, command, **kwargs)

        with FakeStorage() as storage, mock.patch.object(SimulatedExecutor, "run", run):
            self.push(storage)
        sync = ReferenceSync.objects.get()
        self.assertEqual(sync.status, "waiting")
        self.assertIn("deploy the code first", sync.error)
        self.assertIsNone(self.env.reference.applied)

    def test_a_failed_import_marks_the_step_but_keeps_the_healthy_release(self):
        with FakeStorage() as storage:
            self.push(storage)
            with mock.patch.object(SimulatedExecutor, "__init__", lambda s, server, fail_on=None: (setattr(s, "server", server), setattr(s, "fail_on", "import_reference_data"))[0]):
                deployment = self.deploy()
        deployment.refresh_from_db()
        self.assertEqual(deployment.status, Deployment.Status.SUCCEEDED)
        self.assertEqual(deployment.steps.get(key="reference").status, Step.Status.FAILED)
        self.assertEqual(ReferenceSync.objects.get().status, "failed")

    def test_the_import_runs_in_a_one_off_container_the_proxy_ignores(self):
        command = services.import_command(self.env, services.server_dir(self.env))
        self.assertIn("run --rm --no-deps -T --label traefik.enable=false", command)
        self.assertIn("-v /var/lib/orbit/reference/shop-production:/reference:ro backend python manage.py import_reference_data /reference", command)

    def test_project_page_and_manual_sync(self):
        self.deploy()
        client = signed_in_client(self.user)
        with FakeStorage() as storage:
            services.env_state(self.env).__class__.objects.filter(environment=self.env).update(auto=False)
            self.push(storage)
            page = client.get(f"/api/v1/projects/{self.project.id}/reference/").json()
            self.assertTrue(page["supported"])
            self.assertEqual(page["token"], self.token)
            self.assertFalse(page["environments"][0]["up_to_date"])
            response = client.post(f"/api/v1/environments/{self.env.id}/reference/sync/", {}, format="json")
            self.assertEqual(response.status_code, 202, response.content)
            page = client.get(f"/api/v1/projects/{self.project.id}/reference/").json()
        self.assertTrue(page["environments"][0]["up_to_date"])
        detail = client.get(f"/api/v1/reference-syncs/{response.json()['id']}/").json()
        self.assertIn("natural key", detail["log"])

    def test_rotating_the_token_retires_the_old_one(self):
        client = signed_in_client(self.user)
        new = client.post(f"/api/v1/projects/{self.project.id}/reference/rotate-token/").json()["token"]
        self.assertNotEqual(new, self.token)
        self.assertEqual(self.hooks.post(f"/api/v1/hooks/reference/{self.token}/blobs", {"blobs": []}, format="json").status_code, 404)
        self.assertEqual(json.loads(self.hooks.post(f"/api/v1/hooks/reference/{new}/blobs", {"blobs": []}, format="json").content)["upload"], {})
