"""Tests unitaires de la couche d'authentification et de gestion des membres projet."""

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.security.auth import (
    TokenIdentityProvider,
    hash_password,
    verify_password,
)
from backend.storage.sqlite_store import SQLiteStore


class AuthTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "auth-test.sqlite3"
        self.store = SQLiteStore(self.db_path)
        self.local_token = "a" * 40
        os.environ["DATACOACH_COOKIE_SECURE"] = "false"
        self.identity = TokenIdentityProvider(
            {self.local_token: "local-owner"},
            {"http://testserver"},
        )
        self.app = create_app(store=self.store, identity=self.identity)
        self.client = TestClient(self.app)

    def tearDown(self):
        self._tmp.cleanup()

    def test_password_hash_and_verify(self):
        encoded = hash_password("SecretMotDePasse123!")
        self.assertTrue(encoded.startswith("scrypt$"))
        self.assertTrue(verify_password("SecretMotDePasse123!", encoded))
        self.assertFalse(verify_password("MauvaisMotDePasse", encoded))
        self.assertFalse(verify_password("SecretMotDePasse123!", "invalid$hash"))

    def test_register_login_me_logout_flow(self):
        # Register
        reg = self.client.post("/api/auth/register", json={
            "email": "Alice@Example.com",
            "password": "Password123!",
            "display_name": "Alice",
        })
        self.assertEqual(reg.status_code, 201, reg.text)
        data = reg.json()
        self.assertEqual(data["user"]["email"], "alice@example.com")
        self.assertNotIn("password_hash", data["user"])
        token = data["token"]

        # Duplicate email rejected
        dup = self.client.post("/api/auth/register", json={
            "email": "alice@example.com",
            "password": "OtherPassword123!",
        })
        self.assertEqual(dup.status_code, 409)

        # /api/auth/me works with bearer token
        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["auth_mode"], "account")
        self.assertEqual(me.json()["user"]["email"], "alice@example.com")

        # Logout revokes DB session
        out = self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(out.status_code, 200)
        after_logout = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(after_logout.status_code, 401)

        # Wrong password rejected
        bad = self.client.post("/api/auth/login", json={
            "email": "alice@example.com",
            "password": "WrongPassword!",
        })
        self.assertEqual(bad.status_code, 401)

        # Valid login issues new session token
        login = self.client.post("/api/auth/login", json={
            "email": "alice@example.com",
            "password": "Password123!",
        })
        self.assertEqual(login.status_code, 200)
        self.assertNotEqual(login.json()["token"], token)

    def test_backward_compat_local_token(self):
        res = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {self.local_token}"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["auth_mode"], "local_token")
        self.assertEqual(res.json()["user"]["user_id"], "local-owner")

    def test_project_member_sharing_roles(self):
        alice = self.client.post("/api/auth/register", json={
            "email": "alice@example.com", "password": "Password123!", "display_name": "Alice",
        }).json()
        bob = self.client.post("/api/auth/register", json={
            "email": "bob@example.com", "password": "Password123!", "display_name": "Bob",
        }).json()

        alice_headers = {"Authorization": f"Bearer {alice['token']}"}
        bob_headers = {"Authorization": f"Bearer {bob['token']}"}

        proj = self.client.post("/api/projects", json={"name": "Ventes"}, headers=alice_headers).json()
        pid = proj["project_id"]

        # Bob cannot access before sharing
        self.assertEqual(self.client.get(f"/api/projects/{pid}/members", headers=bob_headers).status_code, 403)

        # Alice invites Bob as viewer
        add = self.client.post(
            f"/api/projects/{pid}/members",
            json={"email": "bob@example.com", "role": "viewer"},
            headers=alice_headers,
        )
        self.assertEqual(add.status_code, 201, add.text)

        # Bob can read project list & members, but cannot rename or delete
        self.assertEqual(self.client.get(f"/api/projects/{pid}/members", headers=bob_headers).status_code, 200)
        self.assertEqual(
            self.client.patch(f"/api/projects/{pid}", json={"name": "Hack"}, headers=bob_headers).status_code,
            403,
        )

        # Alice promotes Bob to editor -> Bob can rename
        promote = self.client.post(
            f"/api/projects/{pid}/members",
            json={"email": "bob@example.com", "role": "editor"},
            headers=alice_headers,
        )
        self.assertEqual(promote.status_code, 201)
        self.assertEqual(
            self.client.patch(f"/api/projects/{pid}", json={"name": "Ventes Q4"}, headers=bob_headers).status_code,
            200,
        )

        # Bob still cannot delete project or remove owner
        self.assertEqual(self.client.delete(f"/api/projects/{pid}", headers=bob_headers).status_code, 403)

        # Alice removes Bob
        rem = self.client.delete(
            f"/api/projects/{pid}/members/{bob['user']['user_id']}",
            headers=alice_headers,
        )
        self.assertEqual(rem.status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/members", headers=bob_headers).status_code, 403)


if __name__ == "__main__":
    unittest.main()
