from rest_framework.test import APIClient

from apps.cars.models import Car
from apps.common.testing import MarketplaceTestCase, car_payload
from apps.subscriptions.models import Plan
from apps.subscriptions.services import activate_subscription


class AdminActsAsDealerTests(MarketplaceTestCase):
    """Администратор работает в кабинете салона через заголовок X-Act-As-Dealer."""

    def setUp(self):
        super().setUp()
        self.plan = Plan.objects.get(code="business")
        activate_subscription(self.dealer_a, self.plan, 1, amount="2100", payment_method="cash")
        self.car_a = self.make_car(self.dealer_a)
        self.car_b = self.make_car(self.dealer_b)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)

    def as_dealer(self, dealer):
        return {"HTTP_X_ACT_AS_DEALER": str(dealer.pk)}

    def test_admin_without_header_has_no_dashboard(self):
        self.assertEqual(self.admin_client.get("/api/dashboard/cars/").status_code, 403)
        self.assertEqual(self.admin_client.get("/api/dashboard/dealer/").status_code, 403)

    def test_admin_sees_only_chosen_dealer(self):
        resp = self.admin_client.get("/api/dashboard/cars/", **self.as_dealer(self.dealer_a))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([c["id"] for c in resp.data["results"]], [str(self.car_a.pk)])
        profile = self.admin_client.get("/api/dashboard/dealer/", **self.as_dealer(self.dealer_a))
        self.assertEqual(profile.data["name"], self.dealer_a.name)
        # Машина другого салона в этом кабинете не видна
        other = self.admin_client.get(f"/api/dashboard/cars/{self.car_b.pk}/", **self.as_dealer(self.dealer_a))
        self.assertEqual(other.status_code, 404)

    def test_admin_creates_car_for_dealer(self):
        resp = self.admin_client.post(
            "/api/dashboard/cars/", car_payload(self.model, self.city), format="json", **self.as_dealer(self.dealer_a)
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        car = Car.objects.get(pk=resp.data["id"])
        self.assertEqual(car.dealer, self.dealer_a)
        self.assertEqual(car.owner, self.admin)  # видно, что выложил администратор

    def test_admin_edits_dealer_profile(self):
        resp = self.admin_client.patch(
            "/api/dashboard/dealer/", {"description": "Обновил админ"}, format="json", **self.as_dealer(self.dealer_a)
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.dealer_a.refresh_from_db()
        self.assertEqual(self.dealer_a.description, "Обновил админ")

    def test_plan_limit_applies_to_admin(self):
        Plan.objects.filter(pk=self.plan.pk).update(max_active_cars=1)  # car_a уже активна
        resp = self.admin_client.post(
            "/api/dashboard/cars/", car_payload(self.model, self.city), format="json", **self.as_dealer(self.dealer_a)
        )
        self.assertNotEqual(resp.status_code, 201)
        self.assertEqual(Car.objects.filter(dealer=self.dealer_a).count(), 1)

    def test_manager_cannot_switch_dealer_with_header(self):
        client = APIClient()
        client.force_authenticate(self.manager_a)
        resp = client.get("/api/dashboard/cars/", **self.as_dealer(self.dealer_b))
        self.assertEqual([c["id"] for c in resp.data["results"]], [str(self.car_a.pk)])
        client.patch("/api/dashboard/dealer/", {"description": "взлом"}, format="json", **self.as_dealer(self.dealer_b))
        self.dealer_b.refresh_from_db()
        self.assertNotEqual(self.dealer_b.description, "взлом")

    def test_unknown_or_bad_dealer_id(self):
        for value in ("999999", "abc", ""):
            resp = self.admin_client.get("/api/dashboard/cars/", HTTP_X_ACT_AS_DEALER=value)
            self.assertEqual(resp.status_code, 403, value)

    def test_admin_subscription_and_report_for_dealer(self):
        sub = self.admin_client.get("/api/dashboard/subscription/", **self.as_dealer(self.dealer_a))
        self.assertEqual(sub.status_code, 200)
        self.assertIsNotNone(sub.data["subscription"])
        report = self.admin_client.get("/api/dashboard/report/", **self.as_dealer(self.dealer_a))
        self.assertEqual(report.status_code, 200)
