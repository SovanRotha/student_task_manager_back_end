import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from google.auth.exceptions import GoogleAuthError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from back_end_student_task_manager.core import config
from back_end_student_task_manager.database.connection import get_db
from back_end_student_task_manager.main import app
from back_end_student_task_manager.model.user import User


class GoogleAuthTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        User.__table__.create(bind=self.engine)
        self.TestingSessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
        )

        def override_get_db():
            db = self.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        User.__table__.drop(bind=self.engine)
        self.engine.dispose()

    def test_google_register_then_login_and_me(self):
        claims = {
            "sub": "google-sub-123",
            "email": "Student@Example.com",
            "email_verified": True,
            "name": "Alice Student",
            "picture": "https://example.com/avatar.png",
            "aud": "client-1.apps.googleusercontent.com",
        }

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1.apps.googleusercontent.com"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value=claims,
            ) as mock_verify,
        ):
            register_resp = self.client.post(
                "/api/auth/google",
                json={"id_token": "valid-google-token"},
            )
            self.assertEqual(register_resp.status_code, 200, register_resp.text)
            data = register_resp.json()
            self.assertTrue(data["is_new_user"])
            self.assertEqual(data["token_type"], "bearer")
            self.assertEqual(data["user"]["email"], "student@example.com")
            self.assertEqual(data["user"]["name"], "Alice Student")
            self.assertEqual(data["user"]["profile"], "https://example.com/avatar.png")
            self.assertEqual(data["user"]["auth_provider"], "google")
            mock_verify.assert_called_once()

            me_resp = self.client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {data['access_token']}"},
            )
            self.assertEqual(me_resp.status_code, 200)
            self.assertEqual(me_resp.json()["id"], data["user"]["id"])

            # Subsequent sign-in using `credential` alias should log in existing user
            login_resp = self.client.post(
                "/api/auth/google",
                json={"credential": "valid-google-token-2"},
            )
            self.assertEqual(login_resp.status_code, 200)
            login_data = login_resp.json()
            self.assertFalse(login_data["is_new_user"])
            self.assertEqual(login_data["user"]["id"], data["user"]["id"])

    def test_google_links_existing_local_user_and_preserves_password_login(self):
        reg_resp = self.client.post(
            "/api/register",
            json={
                "name": "Bob Local",
                "email": "bob@example.com",
                "password": "StrongPassword123",
            },
        )
        self.assertEqual(reg_resp.status_code, 201, reg_resp.text)
        local_user_id = reg_resp.json()["id"]

        claims = {
            "sub": "google-sub-bob",
            "email": "Bob@example.com",
            "email_verified": True,
            "name": "Bob Google",
            "picture": "https://example.com/bob.png",
            "aud": "client-1.apps.googleusercontent.com",
        }

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1.apps.googleusercontent.com"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value=claims,
            ),
        ):
            google_resp = self.client.post(
                "/api/auth/google",
                json={"id_token": "bob-google-token"},
            )
            self.assertEqual(google_resp.status_code, 200)
            google_data = google_resp.json()
            self.assertFalse(google_data["is_new_user"])
            self.assertEqual(google_data["user"]["id"], local_user_id)
            self.assertEqual(google_data["user"]["auth_provider"], "local")
            self.assertEqual(google_data["user"]["profile"], "https://example.com/bob.png")

        # Existing password login still works
        pw_login = self.client.post(
            "/api/auth/login",
            json={"email": "bob@example.com", "password": "StrongPassword123"},
        )
        self.assertEqual(pw_login.status_code, 200)

    def test_google_only_user_password_login_returns_401(self):
        claims = {
            "sub": "google-sub-nopass",
            "email": "nopass@example.com",
            "email_verified": True,
            "name": "No Pass",
            "aud": "client-1.apps.googleusercontent.com",
        }
        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1.apps.googleusercontent.com"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value=claims,
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 200)

        pw_resp = self.client.post(
            "/api/auth/login",
            json={"email": "nopass@example.com", "password": "any-password"},
        )
        self.assertEqual(pw_resp.status_code, 401)

    def test_rejects_invalid_and_unverified_tokens(self):
        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1.apps.googleusercontent.com"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                side_effect=ValueError("Token expired"),
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "bad-token"})
            self.assertEqual(resp.status_code, 401)

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1.apps.googleusercontent.com"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value={
                    "sub": "sub-1",
                    "email": "unverified@example.com",
                    "email_verified": False,
                    "aud": "client-1.apps.googleusercontent.com",
                },
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "unverified"})
            self.assertEqual(resp.status_code, 401)

    def test_multiple_client_ids_and_missing_config(self):
        with patch.object(config, "GOOGLE_CLIENT_ID", None):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 500)

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-a, client-b"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value={
                    "sub": "sub-multi",
                    "email": "multi@example.com",
                    "email_verified": True,
                    "aud": "client-c",
                },
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 401)

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-a, client-b"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value={
                    "sub": "sub-multi",
                    "email": "multi@example.com",
                    "email_verified": True,
                    "aud": "client-b",
                },
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 200)

    def test_inactive_user_and_account_conflict_and_service_unavailable(self):
        with self.TestingSessionLocal() as db:
            db.add(
                User(
                    name="Inactive",
                    email="inactive@example.com",
                    password=None,
                    google_id="sub-inactive",
                    auth_provider="google",
                    status="inactive",
                )
            )
            db.add(
                User(
                    name="Conflict",
                    email="conflict@example.com",
                    password=None,
                    google_id="sub-original",
                    auth_provider="google",
                    status="active",
                )
            )
            db.commit()

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value={
                    "sub": "sub-inactive",
                    "email": "inactive@example.com",
                    "email_verified": True,
                    "aud": "client-1",
                },
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 403)

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                return_value={
                    "sub": "sub-attacker",
                    "email": "conflict@example.com",
                    "email_verified": True,
                    "aud": "client-1",
                },
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 409)

        with (
            patch.object(config, "GOOGLE_CLIENT_ID", "client-1"),
            patch(
                "back_end_student_task_manager.service.auth_service.google_id_token.verify_oauth2_token",
                side_effect=GoogleAuthError("Network unreachable"),
            ),
        ):
            resp = self.client.post("/api/auth/google", json={"id_token": "tok"})
            self.assertEqual(resp.status_code, 503)

    def test_blank_token_rejected(self):
        resp = self.client.post("/api/auth/google", json={"id_token": "   "})
        self.assertEqual(resp.status_code, 422)


if __name__ == "__main__":
    unittest.main()
