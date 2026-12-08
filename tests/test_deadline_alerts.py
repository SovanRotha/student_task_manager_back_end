from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from back_end_student_task_manager.core import config
from back_end_student_task_manager.core.security import create_access_token
from back_end_student_task_manager.database.connection import get_db
from back_end_student_task_manager.main import app
from back_end_student_task_manager.model.category import Category
from back_end_student_task_manager.model.notification import Notification
from back_end_student_task_manager.model.task import Task
from back_end_student_task_manager.model.user import User
from back_end_student_task_manager.schema.task import TaskCreate, TaskUpdate
from back_end_student_task_manager.service import (
    deadline_alert_service,
    email_service,
    task_service,
)


class DeadlineAndTaskAlertTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        for table in (
            User.__table__,
            Category.__table__,
            Task.__table__,
            Notification.__table__,
        ):
            table.create(bind=self.engine)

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
        for table in (
            Notification.__table__,
            Task.__table__,
            Category.__table__,
            User.__table__,
        ):
            table.drop(bind=self.engine)
        self.engine.dispose()

    def _seed_user(self, email="student@gmail.com", name="Student", status="active") -> User:
        with self.TestingSessionLocal() as db:
            user = User(
                name=name,
                email=email,
                password=None,
                auth_provider="google",
                status=status,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return user

    def test_one_hour_deadline_window_and_idempotency(self):
        self.assertEqual(config.DEADLINE_REMINDER_HOURS, 1)
        user = self._seed_user()
        now = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
        within_one_hour = now + timedelta(minutes=45)
        outside_one_hour = now + timedelta(hours=2)
        past_due = now - timedelta(minutes=15)

        with self.TestingSessionLocal() as db:
            upcoming_task = Task(
                user_id=user.id,
                title="Submit Lab Report",
                priority="high",
                status="pending",
                due_date=within_one_hour,
            )
            completed_task = Task(
                user_id=user.id,
                title="Completed Quiz",
                status="completed",
                due_date=within_one_hour,
                completed_at=now - timedelta(minutes=30),
            )
            far_task = Task(
                user_id=user.id,
                title="Later Today Essay",
                status="pending",
                due_date=outside_one_hour,
            )
            overdue_task = Task(
                user_id=user.id,
                title="Past Homework",
                status="pending",
                due_date=past_due,
            )
            db.add_all([upcoming_task, completed_task, far_task, overdue_task])
            db.commit()
            db.refresh(upcoming_task)
            upcoming_task_id = upcoming_task.id

        with (
            patch.object(config, "DEADLINE_REMINDER_HOURS", 1),
            patch(
                "back_end_student_task_manager.service.deadline_alert_service.send_deadline_reminder_email",
                return_value=True,
            ) as mock_send,
        ):
            with self.TestingSessionLocal() as db:
                first_run = deadline_alert_service.process_upcoming_deadline_alerts(
                    db, now=now
                )

            self.assertEqual(first_run["checked"], 1)
            self.assertEqual(first_run["notifications_created"], 1)
            self.assertEqual(first_run["emails_sent"], 1)
            mock_send.assert_called_once()
            self.assertEqual(mock_send.call_args.kwargs["recipient"], "student@gmail.com")
            self.assertEqual(mock_send.call_args.kwargs["task_title"], "Submit Lab Report")

            # Second run for same unchanged due_date should not duplicate
            with self.TestingSessionLocal() as db:
                second_run = deadline_alert_service.process_upcoming_deadline_alerts(
                    db, now=now + timedelta(minutes=5)
                )
            self.assertEqual(second_run["notifications_created"], 0)
            self.assertEqual(second_run["emails_sent"], 0)

            # Updating due_date to a new deadline within 1 hour triggers a fresh alert
            new_due = now + timedelta(minutes=50)
            with self.TestingSessionLocal() as db:
                task = db.query(Task).filter(Task.id == upcoming_task_id).first()
                task.due_date = new_due
                db.commit()

                third_run = deadline_alert_service.process_upcoming_deadline_alerts(
                    db, now=now + timedelta(minutes=10)
                )
            self.assertEqual(third_run["notifications_created"], 1)
            self.assertEqual(third_run["emails_sent"], 1)

    def test_saves_in_app_notification_even_if_email_fails(self):
        user = self._seed_user(email="offline@gmail.com")
        now = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)

        with self.TestingSessionLocal() as db:
            db.add(
                Task(
                    user_id=user.id,
                    title="Math Problem Set",
                    status="pending",
                    due_date=now + timedelta(minutes=30),
                )
            )
            db.commit()

        with patch(
            "back_end_student_task_manager.service.deadline_alert_service.send_deadline_reminder_email",
            return_value=False,
        ):
            with self.TestingSessionLocal() as db:
                result = deadline_alert_service.process_upcoming_deadline_alerts(
                    db, now=now
                )
                saved = db.query(Notification).filter(Notification.user_id == user.id).all()

        self.assertEqual(result["notifications_created"], 1)
        self.assertEqual(result["emails_sent"], 0)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].notification_type, "deadline_reminder")

    def test_check_deadlines_endpoint_scopes_to_current_user(self):
        user1 = self._seed_user(email="u1@gmail.com", name="User One")
        user2 = self._seed_user(email="u2@gmail.com", name="User Two")
        soon = datetime.now(timezone.utc) + timedelta(minutes=30)

        with self.TestingSessionLocal() as db:
            db.add_all(
                [
                    Task(user_id=user1.id, title="User1 Task", status="pending", due_date=soon),
                    Task(user_id=user2.id, title="User2 Task", status="pending", due_date=soon),
                ]
            )
            db.commit()

        token = create_access_token(user1.id)
        with patch(
            "back_end_student_task_manager.service.deadline_alert_service.send_deadline_reminder_email",
            return_value=True,
        ):
            resp = self.client.post(
                "/api/notifications/check-deadlines",
                headers={"Authorization": f"Bearer {token}"},
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["notifications_created"], 1)
        self.assertEqual(body["emails_sent"], 1)
        self.assertEqual(body["notifications"][0]["user_id"], user1.id)
        self.assertEqual(body["notifications"][0]["notification_type"], "deadline_reminder")

    def test_task_create_and_complete_create_notifications_and_emails(self):
        user = self._seed_user(email="student@gmail.com", name="Alice")
        token = create_access_token(user.id)
        due_soon = datetime.now(timezone.utc) + timedelta(minutes=45)

        with (
            patch(
                "back_end_student_task_manager.service.task_service.activity_service.log_activity"
            ),
            patch(
                "back_end_student_task_manager.router.task.send_task_created_email"
            ) as mock_created_email,
            patch(
                "back_end_student_task_manager.router.task.send_task_completed_email"
            ) as mock_completed_email,
            patch(
                "back_end_student_task_manager.router.task.check_user_deadlines_in_background"
            ) as mock_bg_deadline,
        ):
            create_resp = self.client.post(
                "/api/tasks/",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "title": "Physics Homework",
                    "user_id": user.id,
                    "due_date": due_soon.isoformat(),
                },
            )
            self.assertEqual(create_resp.status_code, 200, create_resp.text)
            task_id = create_resp.json()["id"]
            mock_created_email.assert_called_once()
            mock_bg_deadline.assert_called_once_with(user.id)

            # Change status to completed -> congratulation notification & email
            complete_resp = self.client.put(
                f"/api/tasks/{task_id}",
                headers={"Authorization": f"Bearer {token}"},
                json={"status": "completed"},
            )
            self.assertEqual(complete_resp.status_code, 200, complete_resp.text)
            self.assertTrue(complete_resp.json()["completed"])
            mock_completed_email.assert_called_once_with(
                "student@gmail.com",
                "Alice",
                "Physics Homework",
            )

            # Updating title while already completed should NOT resend completion alert
            reedit_resp = self.client.put(
                f"/api/tasks/{task_id}",
                headers={"Authorization": f"Bearer {token}"},
                json={"title": "Physics Homework Final"},
            )
            self.assertEqual(reedit_resp.status_code, 200)
            mock_completed_email.assert_called_once()

        with self.TestingSessionLocal() as db:
            notifications = (
                db.query(Notification)
                .filter(Notification.user_id == user.id)
                .order_by(Notification.id.asc())
                .all()
            )
        self.assertEqual(
            [n.notification_type for n in notifications],
            ["task_created", "task_completed"],
        )
        self.assertIn("created successfully", notifications[0].message)
        self.assertIn("Congratulations!", notifications[1].message)

    def test_task_service_completed_boolean_also_marks_status_completed(self):
        user = self._seed_user()
        with (
            patch(
                "back_end_student_task_manager.service.task_service.activity_service.log_activity"
            ),
            self.TestingSessionLocal() as db,
        ):
            created = task_service.create(
                db,
                TaskCreate(title="Chemistry Lab", user_id=user.id),
                user.id,
            )
            updated, just_completed = task_service.update_with_events(
                db,
                created.id,
                TaskUpdate(completed=True),
                user.id,
            )
            self.assertTrue(just_completed)
            self.assertEqual(updated.status, "completed")
            self.assertIsNotNone(updated.completed_at)

    def test_gmail_smtp_email_templates_escape_html(self):
        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__.return_value = smtp_instance

        with (
            patch.object(config, "EMAIL_HOST", "smtp.gmail.com"),
            patch.object(config, "EMAIL_PORT", 587),
            patch.object(config, "EMAIL_USERNAME", "sender@gmail.com"),
            patch.object(config, "EMAIL_PASSWORD", "app-password"),
            patch.object(config, "EMAIL_FROM", "sender@gmail.com"),
            patch.object(config, "EMAIL_USE_TLS", True),
            patch(
                "back_end_student_task_manager.service.email_service.smtplib.SMTP",
                return_value=smtp_cm,
            ),
        ):
            self.assertTrue(
                email_service.send_deadline_reminder_email(
                    recipient="student@gmail.com",
                    user_name="Alice <Test>",
                    task_title="Finish <Lab>",
                    due_date=datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc),
                    remaining_text="in 30 minutes",
                    task_priority="high",
                )
            )
            self.assertTrue(
                email_service.send_task_created_email(
                    recipient="student@gmail.com",
                    user_name="Alice <Test>",
                    task_title="New <Task>",
                )
            )
            self.assertTrue(
                email_service.send_task_completed_email(
                    recipient="student@gmail.com",
                    user_name="Alice <Test>",
                    task_title="Done <Task>",
                )
            )

        self.assertEqual(smtp_instance.send_message.call_count, 3)
        deadline_msg = smtp_instance.send_message.call_args_list[0].args[0]
        created_msg = smtp_instance.send_message.call_args_list[1].args[0]
        completed_msg = smtp_instance.send_message.call_args_list[2].args[0]

        self.assertIn("Deadline approaching: Finish <Lab>", deadline_msg["Subject"])
        self.assertIn("Alice &lt;Test&gt;", deadline_msg.get_body(preferencelist=("html",)).get_content())
        self.assertIn("Task created: New <Task>", created_msg["Subject"])
        self.assertIn("New &lt;Task&gt;", created_msg.get_body(preferencelist=("html",)).get_content())
        self.assertIn("Task completed: Done <Task>", completed_msg["Subject"])
        self.assertIn("Congratulations!", completed_msg.get_body(preferencelist=("html",)).get_content())

    def test_resend_sets_user_agent_header(self):
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"id":"email_123"}'
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_response

        with (
            patch.object(config, "EMAIL_PROVIDER", "resend"),
            patch.object(config, "RESEND_API_KEY", "re_test_key"),
            patch.object(config, "EMAIL_FROM", "onboarding@resend.dev"),
            patch.object(config, "EMAIL_REPLY_TO", "owner@gmail.com"),
            patch(
                "back_end_student_task_manager.service.email_service.urlopen",
                return_value=mock_cm,
            ) as mock_urlopen,
        ):
            sent = email_service.send_notification_email(
                recipient="student@gmail.com",
                title="Test Alert",
                message="Hello from Resend",
            )

        self.assertTrue(sent)
        mock_urlopen.assert_called_once()
        req = mock_urlopen.call_args.args[0]
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers.get("user-agent"), "StudentTaskManager/1.0")
        self.assertEqual(headers.get("authorization"), "Bearer re_test_key")


if __name__ == "__main__":
    unittest.main()
