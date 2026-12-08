import unittest
from datetime import datetime
from unittest.mock import patch

from back_end_student_task_manager.service.telegram_service import (
    send_category_created_telegram,
    send_task_created_telegram,
)


class TelegramNotificationTests(unittest.TestCase):
    @patch(
        "back_end_student_task_manager.service.telegram_service.send_notification_telegram"
    )
    def test_task_created_message_includes_task_details(self, send_notification):
        send_notification.return_value = True

        result = send_task_created_telegram(
            "Read chapter 1",
            datetime(2026, 1, 2, 15, 4),
            "high",
            "Study",
        )

        self.assertTrue(result)
        send_notification.assert_called_once_with(
            "✅ TASK CREATED",
            "📝 Read chapter 1\n"
            "📅 Due: Jan 02, 2026 15:04\n"
            "⚡ Priority: High\n"
            "📂 Category: Study",
        )

    @patch(
        "back_end_student_task_manager.service.telegram_service.send_notification_telegram"
    )
    def test_category_created_message_includes_optional_description(
        self, send_notification
    ):
        send_category_created_telegram("School", "Classes and assignments")

        send_notification.assert_called_once_with(
            "✅ CATEGORY CREATED",
            "📂 School\n🗒 Classes and assignments",
        )


if __name__ == "__main__":
    unittest.main()
