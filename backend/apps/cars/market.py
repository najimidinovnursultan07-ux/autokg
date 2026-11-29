"""
Оценка цены объявления по рынку и подбор похожих объявлений.

Цена сравнивается с медианой похожих активных объявлений: та же модель, то же
состояние, год ±1 (если таких мало — ±2). Цены в долларах пересчитываются
в сомы по курсу НБКР; если курса нет — сравниваем только объявления в той же валюте.
"""
from decimal import Decimal
from statistics import median

from django.core.cache import cache
from django.db.models import Case, IntegerField, Q, Value, When

from apps.common.rates import get_rates

from .models import CarCondition

MIN_COMPARABLES = 3
GOOD_PRICE_RATIO = Decimal("0.92")   # на 8% и больше дешевле рынка
HIGH_PRICE_RATIO = Decimal("1.08")   # на 8% и больше дороже рынка
SIMILAR_LIMIT = 8
SIMILAR_PRICE_SPREAD = Decimal("0.3")


RATE_CACHE_KEY = "market_usd_rate"
RATE_CACHE_SECONDS = 10 * 60


def usd_rate():
    """Курс USD в сомах. Неудачу тоже кэшируем, чтобы каталог не ждал НБКР на каждом запросе."""
    cached = cache.get(RATE_CACHE_KEY)
    if cached is not None:
        return cached or None
    rates = get_rates() or {}
    try:
        rate = Decimal(str(rates.get("rates", {}).get("USD")))
    except Exception:
        rate = Decimal(0)
    if not rate.is_finite() or rate <= 0:
        rate = Decimal(0)
    cache.set(RATE_CACHE_KEY, rate, RATE_CACHE_SECONDS)
    return rate or None


def to_kgs(price, currency, rate):
    if currency == "KGS":
        return Decimal(price)
    if rate is None:
        return None
    return Decimal(price) * rate


def from_kgs(amount, currency, rate):
    if currency == "KGS":
        return amount
    return amount / rate


def round_price(amount, currency):
    step = Decimal(100) if currency == "USD" else Decimal(10_000)
    return int((amount / step).quantize(Decimal(1)) * step)


def estimate_prices(cars, public_cars):
    """
    {car.pk: {"rating": "good"|"fair"|"high", "median_price", "currency", "count"}}
    для машин, у которых достаточно похожих объявлений. Один запрос на всю страницу.
    """
    cars = [car for car in cars if car.condition != CarCondition.DAMAGED]
    if not cars:
        return {}
    rows = list(
        public_cars.prefetch_related(None)
        .filter(model_id__in={car.model_id for car in cars})
        .exclude(condition=CarCondition.DAMAGED)
        .values_list("pk", "model_id", "condition", "year", "price", "currency")
    )
    # Курс нужен, только если в выборке есть цены в долларах
    needs_rate = any(row[5] != "KGS" for row in rows) or any(car.currency != "KGS" for car in cars)
    rate = usd_rate() if needs_rate else None
    by_group = {}
    for pk, model_id, condition, year, price, currency in rows:
        if rate is None and currency != "KGS":
            continue
        by_group.setdefault((model_id, condition), []).append((pk, year, to_kgs(price, currency, rate)))

    result = {}
    for car in cars:
        if rate is None and car.currency != "KGS":
            continue
        own = to_kgs(car.price, car.currency, rate)
        group = [item for item in by_group.get((car.model_id, car.condition), ()) if item[0] != car.pk]
        prices = []
        for spread in (1, 2):
            prices = [price for _, year, price in group if abs(year - car.year) <= spread]
            if len(prices) >= MIN_COMPARABLES:
                break
        if len(prices) < MIN_COMPARABLES or not own:
            continue
        market = Decimal(median(prices))
        ratio = own / market
        rating = "good" if ratio <= GOOD_PRICE_RATIO else "high" if ratio >= HIGH_PRICE_RATIO else "fair"
        result[car.pk] = {
            "rating": rating,
            "median_price": round_price(from_kgs(market, car.currency, rate), car.currency),
            "currency": car.currency,
            "count": len(prices),
        }
    return result


def similar_cars(car, public_cars, limit=SIMILAR_LIMIT):
    """Сначала та же модель (ближе по году), затем того же вида и кузова в похожей цене."""
    base = public_cars.exclude(pk=car.pk)
    same_model = list(
        base.filter(model_id=car.model_id)
        .annotate(year_gap=Case(
            *[When(year=car.year + d, then=Value(abs(d))) for d in range(-3, 4)],
            default=Value(99), output_field=IntegerField(),
        ))
        .order_by("year_gap", "-published_at")[:limit]
    )
    if len(same_model) >= limit:
        return same_model
    low = car.price * (1 - SIMILAR_PRICE_SPREAD)
    high = car.price * (1 + SIMILAR_PRICE_SPREAD)
    others = base.filter(
        vehicle_type=car.vehicle_type,
        currency=car.currency,
        price__gte=low,
        price__lte=high,
    ).exclude(pk__in=[c.pk for c in same_model])
    if car.body_type:
        others = others.filter(Q(body_type=car.body_type) | Q(model__brand_id=car.model.brand_id))
    return same_model + list(others.order_by("-published_at")[: limit - len(same_model)])
