from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone

from apps.alerts import channel
from apps.alerts.services import run_alerts
from apps.cars.models import Car
from apps.common.testing import MarketplaceTestCase
from apps.subscriptions.models import Plan
from apps.subscriptions.services import activate_subscription

SETTINGS = dict(
    TELEGRAM_ALERTS_BOT_TOKEN="123:abc",
    TELEGRAM_ALERTS_BOT_USERNAME="autobuy_alerts_bot",
    TELEGRAM_CHANNEL_ID="@autobuy_test",
    FRONTEND_URL="https://autobuy.test",
    ALERTS_RUN_INLINE=True,
)


@override_settings(**SETTINGS)
class ChannelAutopostTests(MarketplaceTestCase):
    def setUp(self):
        super().setUp()
        activate_subscription(self.dealer_a, Plan.objects.get(code="business"), 1, amount="2100", payment_method="cash")
        self.sent = []
        self.reply = {"message_id": 1}
        patcher = patch("apps.alerts.telegram.call", side_effect=self.fake_call)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_call(self, method, payload):
        if payload.get("chat_id") == "@autobuy_test":
            self.sent.append((method, payload))
            return self.reply
        return {"message_id": 1}

    def posts(self):
        return [payload for method, payload in self.sent if method in ("sendMessage", "sendPhoto")]

    def publish(self, **fields):
        with self.captureOnCommitCallbacks(execute=True):
            return self.make_car(
                self.dealer_a, published_at=timezone.now(), steering="right",
                customs_cleared=True, negotiable=True, **fields,
            )

    def test_new_car_posted_once(self):
        car = self.publish()
        posts = self.posts()
        self.assertEqual(len(posts), 1)
        text = posts[0]["text"]
        self.assertIn("Toyota Camry, 2020", text)
        self.assertIn("торг", text)
        self.assertIn("руль правый", text)
        self.assertIn("растаможен", text)
        self.assertIn(f"https://autobuy.test/cars/{car.pk}", str(posts[0]["reply_markup"]))
        car.refresh_from_db()
        self.assertIsNotNone(car.channel_posted_at)

        car.price = "700000"
        with self.captureOnCommitCallbacks(execute=True):
            car.save()
        run_alerts()
        self.assertEqual(len(self.posts()), 1)

    def test_hidden_or_old_cars_not_posted(self):
        self.publish(status=Car.Status.HIDDEN)
        self.make_car(self.dealer_a, published_at=timezone.now() - timedelta(days=10))
        run_alerts()
        self.assertEqual(self.posts(), [])

    def test_failed_post_retried_by_scheduled_run(self):
        self.reply = None  # Telegram не ответил
        car = self.publish()
        car.refresh_from_db()
        self.assertIsNone(car.channel_posted_at)

        self.reply = {"message_id": 2}
        Car.objects.filter(pk=car.pk).update(published_at=timezone.now() - timedelta(minutes=5))
        result = run_alerts()
        self.assertEqual(result["channel_posts"], 1)
        car.refresh_from_db()
        self.assertIsNotNone(car.channel_posted_at)

    @override_settings(TELEGRAM_CHANNEL_ID="")
    def test_disabled_without_channel(self):
        self.publish()
        self.assertFalse(channel.is_enabled())
        self.assertEqual(self.posts(), [])
