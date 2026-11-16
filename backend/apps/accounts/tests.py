import pyotp
from rest_framework.test import APIClient

from config.testing import OrbitTestCase as TestCase

from .models import Role, User
from .services import open_session


def signed_in_client(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Session {open_session(user)}")
    return client


class SetupAndLoginTests(TestCase):
    def test_first_setup_creates_the_owner_once(self):
        client = APIClient()
        self.assertTrue(client.get("/api/v1/auth/status/").json()["needs_setup"])
        response = client.post("/api/v1/auth/setup/", {"email": "Owner@Example.com", "name": "Owner", "password": "a-long-password-1"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(User.objects.get().role, Role.OWNER)
        self.assertEqual(User.objects.get().email, "owner@example.com")
        again = client.post("/api/v1/auth/setup/", {"email": "x@example.com", "name": "X", "password": "a-long-password-1"}, format="json")
        self.assertEqual(again.status_code, 409)

    def test_login_then_me_then_logout(self):
        User.objects.create_user("dev@example.com", "a-long-password-1", role=Role.DEVELOPER)
        client = APIClient()
        bad = client.post("/api/v1/auth/login/", {"email": "dev@example.com", "password": "nope"}, format="json")
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()["code"], "bad_credentials")
        token = client.post("/api/v1/auth/login/", {"email": "dev@example.com", "password": "a-long-password-1"}, format="json").json()["token"]
        client.credentials(HTTP_AUTHORIZATION=f"Session {token}")
        self.assertEqual(client.get("/api/v1/auth/me/").json()["email"], "dev@example.com")
        self.assertEqual(client.post("/api/v1/auth/logout/").status_code, 204)
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 401)

    def test_mfa_enrolment_and_login_with_code(self):
        user = User.objects.create_user("o@example.com", "a-long-password-1", role=Role.OWNER)
        client = signed_in_client(user)
        secret = client.post("/api/v1/auth/mfa/enroll/").json()["secret"]
        self.assertEqual(client.post("/api/v1/auth/mfa/confirm/", {"code": "000000"}, format="json").status_code, 400)
        self.assertTrue(client.post("/api/v1/auth/mfa/confirm/", {"code": pyotp.TOTP(secret).now()}, format="json").json()["totp_enabled"])

        anonymous = APIClient()
        first = anonymous.post("/api/v1/auth/login/", {"email": "o@example.com", "password": "a-long-password-1"}, format="json")
        self.assertEqual(first.json()["code"], "mfa_required")
        ok = anonymous.post("/api/v1/auth/login/", {"email": "o@example.com", "password": "a-long-password-1", "code": pyotp.TOTP(secret).now()}, format="json")
        self.assertEqual(ok.status_code, 200)


class TeamTests(TestCase):
    def test_invite_link_is_single_use_and_sets_the_role(self):
        owner = User.objects.create_user("o@example.com", "a-long-password-1", role=Role.OWNER)
        client = signed_in_client(owner)
        token = client.post("/api/v1/team/invites/", {"email": "new@example.com", "role": "viewer"}, format="json").json()["token"]
        anonymous = APIClient()
        self.assertEqual(anonymous.get(f"/api/v1/auth/invite/?token={token}").json()["role"], "viewer")
        joined = anonymous.post("/api/v1/auth/invite/", {"token": token, "name": "New", "password": "another-long-pass-2"}, format="json")
        self.assertEqual(joined.status_code, 201)
        self.assertEqual(User.objects.get(email="new@example.com").role, Role.VIEWER)
        self.assertEqual(anonymous.post("/api/v1/auth/invite/", {"token": token, "name": "Again", "password": "another-long-pass-2"}, format="json").status_code, 404)

    def test_viewer_cannot_write(self):
        viewer = User.objects.create_user("v@example.com", "a-long-password-1", role=Role.VIEWER)
        client = signed_in_client(viewer)
        self.assertEqual(client.get("/api/v1/projects/").status_code, 200)
        self.assertEqual(client.post("/api/v1/projects/", {"name": "x"}, format="json").status_code, 403)
