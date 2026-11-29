from unittest import mock

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.cars.market import estimate_prices
from apps.cars.models import Car, Model
from apps.cars.views import public_cars_queryset
from apps.common.testing import MarketplaceTestCase, car_payload
from apps.subscriptions.models import Plan
from apps.subscriptions.services import activate_subscription

RATES = {"date": "28.11.2026", "rates": {"USD": "87.0000"}, "source": "НБКР"}


class KgFieldsTests(MarketplaceTestCase):
    def setUp(self):
        super().setUp()
        activate_subscription(self.dealer_a, Plan.objects.get(code="business"), 1, amount="2100", payment_method="cash")
        self.client = APIClient()
        self.client.force_authenticate(self.manager_a)

    def create(self, model=None, **overrides):
        payload = car_payload(model or self.model, self.city, **overrides)
        return self.client.post("/api/dashboard/cars/", payload, format="json")

    def test_fields_saved_and_vin_normalized(self):
        resp = self.create(
            steering="right", customs_cleared=True, registered_kg=False,
            exchange_possible=True, negotiable=True, vin="jtd bk-40e 0012 34567",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        car = Car.objects.get(pk=resp.data["id"])
        self.assertEqual(car.steering, "right")
        self.assertIs(car.customs_cleared, True)
        self.assertIs(car.registered_kg, False)
        self.assertTrue(car.exchange_possible and car.negotiable)
        self.assertEqual(car.vin, "JTDBK40E001234567")

    def test_invalid_vin_rejected(self):
        resp = self.create(vin="JTDBK40E00123456O")  # буква O в VIN недопустима
        self.assertEqual(resp.status_code, 400)
        self.assertIn("vin", resp.data["error"]["details"])

    def test_not_specified_by_default(self):
        resp = self.create()
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["steering"], "")
        self.assertIsNone(resp.data["customs_cleared"])

    def test_bicycle_clears_car_only_fields(self):
        bike = Model.objects.create(brand=self.brand, name="Тест-велик", slug="test-velik", vehicle_type="bicycle")
        resp = self.create(
            model=bike, steering="right", vin="JTDBK40E001234567", customs_cleared=True,
            engine_type="", transmission="", drive_type="", body_type="",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        car = Car.objects.get(pk=resp.data["id"])
        self.assertEqual((car.steering, car.vin, car.customs_cleared), ("", "", None))

    def test_catalog_filters(self):
        right = self.make_car(self.dealer_a, steering="right", customs_cleared=True, exchange_possible=True)
        left = self.make_car(self.dealer_a, steering="left", customs_cleared=False)
        unknown = self.make_car(self.dealer_a)

        def ids(query):
            return {item["id"] for item in APIClient().get(f"/api/cars/?{query}").data["results"]}

        self.assertEqual(ids("steering=right"), {str(right.pk)})
        self.assertEqual(ids("customs_cleared=true"), {str(right.pk)})
        self.assertEqual(ids("customs_cleared=false"), {str(left.pk)})
        self.assertEqual(ids("exchange=true"), {str(right.pk)})
        self.assertEqual(ids(""), {str(right.pk), str(left.pk), str(unknown.pk)})


@mock.patch("apps.cars.market.get_rates", return_value=RATES)
class MarketTests(MarketplaceTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        activate_subscription(self.dealer_a, Plan.objects.get(code="business"), 1, amount="2100", payment_method="cash")
        for price in ("1000000", "1050000", "1100000", "950000"):
            self.make_car(self.dealer_a, year=2020, price=price)

    def rating(self, car):
        return estimate_prices([car], public_cars_queryset()).get(car.pk)

    def test_good_fair_high(self, _rates):
        cheap = self.make_car(self.dealer_a, year=2020, price="850000")
        fair = self.make_car(self.dealer_a, year=2021, price="1020000")
        pricey = self.make_car(self.dealer_a, year=2019, price="1300000")
        self.assertEqual(self.rating(cheap)["rating"], "good")
        self.assertEqual(self.rating(fair)["rating"], "fair")
        result = self.rating(pricey)
        self.assertEqual(result["rating"], "high")
        self.assertEqual(result["currency"], "KGS")
        self.assertGreaterEqual(result["count"], 3)

    def test_usd_price_compared_by_rate(self, _rates):
        # 10 000 $ × 87 = 870 000 сом — заметно дешевле медианы ~1 млн
        car = self.make_car(self.dealer_a, year=2020, price="10000", currency="USD")
        result = self.rating(car)
        self.assertEqual(result["rating"], "good")
        self.assertEqual(result["currency"], "USD")
        self.assertEqual(result["median_price"], 11800)

    def test_no_estimate_without_enough_cars_or_for_damaged(self, _rates):
        other = Model.objects.create(brand=self.brand, name="Тест-модель", slug="test-model")
        lonely = self.make_car(self.dealer_a, model=other)
        damaged = self.make_car(self.dealer_a, condition=Car.Condition.DAMAGED)
        self.assertIsNone(self.rating(lonely))
        self.assertIsNone(self.rating(damaged))

    def test_catalog_and_detail_return_rating(self, _rates):
        car = self.make_car(self.dealer_a, year=2020, price="800000")
        listed = {item["id"]: item for item in APIClient().get("/api/cars/").data["results"]}
        self.assertEqual(listed[str(car.pk)]["price_rating"]["rating"], "good")
        detail = APIClient().get(f"/api/cars/{car.pk}/").data
        # медиана 1 025 000, округление до 10 000 сом
        self.assertEqual(detail["price_rating"]["median_price"], 1_020_000)

    def test_similar_puts_same_model_first(self, _rates):
        other = Model.objects.create(brand=self.brand, name="Тест-модель", slug="test-model")
        same_body = self.make_car(self.dealer_a, model=other, price="900000")
        car = Car.objects.filter(model=self.model).first()
        data = APIClient().get(f"/api/cars/{car.pk}/similar/").data
        ids = [item["id"] for item in data]
        self.assertNotIn(str(car.pk), ids)
        self.assertEqual(len(ids), 4)
        self.assertEqual(ids[-1], str(same_body.pk))
