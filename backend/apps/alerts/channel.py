"""
Автопостинг новых объявлений в Telegram-канал сайта.

Публикует бот уведомлений (TELEGRAM_BOT_USER_TOKEN) — его нужно добавить в канал
администратором с правом публиковать сообщения. Канал задаётся TELEGRAM_CHANNEL_ID:
@username публичного канала или числовой id (-100…). Пусто — автопостинг выключен.

Пост уходит через CHANNEL_POST_DELAY после публикации: салон сначала сохраняет
объявление, а фото загружает следующими запросами — ждём, пока они дойдут.
Каждое объявление публикуется один раз (Car.channel_posted_at). Если Telegram
не ответил, отметка снимается и пост повторит плановая рассылка.
"""
import logging
import threading
from datetime import timedelta
from html import escape

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.cars.models import Car
from apps.common.media import FULL_TRANSFORM, cloudinary_variant, file_url

from . import telegram
from .services import format_price, site_url

logger = logging.getLogger(__name__)

CHANNEL_POST_DELAY = 120  # секунд
# Старые объявления (например, отредактированные) в канал не отправляем
RECENT_WINDOW = timedelta(days=3)
MAX_POSTS_PER_RUN = 10

TRANSMISSION_SHORT = {"manual": "механика", "automatic": "автомат", "cvt": "вариатор", "robotic": "робот"}


def channel_id():
    return getattr(settings, "TELEGRAM_CHANNEL_ID", "").strip()


def is_enabled():
    return bool(channel_id() and telegram.bot_token())


def build_caption(car):
    title = f"{car.model.brand.name} {car.model.name}, {car.year}"
    price = format_price(car.price, car.currency)
    if car.negotiable:
        price += " · торг"
    specs = [car.city.name]
    if car.mileage:
        specs.append(f"{car.mileage:,} км".replace(",", " "))
    if car.engine_volume:
        specs.append(f"{float(car.engine_volume):g} л")
    if car.transmission:
        specs.append(TRANSMISSION_SHORT.get(car.transmission, car.get_transmission_display()))
    extras = []
    if car.steering:
        extras.append(f"руль {car.get_steering_display().lower()}")
    if car.customs_cleared is not None:
        extras.append("растаможен" if car.customs_cleared else "не растаможен")
    if car.registered_kg:
        extras.append("на учёте в КР")
    if car.exchange_possible:
        extras.append("обмен")
    if car.murabaha_available and car.dealer.murabaha_enabled:
        extras.append("мурабаха")
    lines = [
        f"🚗 <b>{escape(title)}</b>",
        f"💰 <b>{escape(price)}</b>",
        f"📍 {escape(' · '.join(specs))}",
    ]
    if extras:
        lines.append(f"✅ {escape(', '.join(extras))}")
    lines.append(f"🏢 {escape(car.dealer.name)}")
    return "\n".join(lines)


def cover_url(car):
    images = list(car.images.all())
    if not images:
        return None
    cover = next((image for image in images if image.is_cover), images[0])
    url = file_url(cover.image)
    # Telegram скачивает фото сам — нужен публичный https-адрес (Cloudinary)
    if not url or not url.startswith("https://"):
        return None
    return cloudinary_variant(url, FULL_TRANSFORM)


def post_car(car):
    """Отправляет пост. True — Telegram принял сообщение."""
    link = site_url(f"/cars/{car.pk}")
    markup = {"inline_keyboard": [[{"text": "Смотреть на AutoBuy", "url": link}]]}
    caption = build_caption(car)
    photo = cover_url(car)
    if photo:
        result = telegram.call("sendPhoto", {
            "chat_id": channel_id(),
            "photo": photo,
            "caption": caption,
            "parse_mode": "HTML",
            "reply_markup": markup,
        })
    else:
        result = telegram.call("sendMessage", {
            "chat_id": channel_id(),
            "text": caption,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": markup,
        })
    return result is not None


def pending_cars(now=None):
    from apps.cars.views import public_cars_queryset

    now = now or timezone.now()
    return public_cars_queryset().filter(
        channel_posted_at__isnull=True,
        published_at__gte=now - RECENT_WINDOW,
        published_at__lte=now - timedelta(seconds=CHANNEL_POST_DELAY),
    )


def publish_car(car_id, now=None):
    """Публикует объявление, если оно новое, видно на сайте и ещё не было в канале."""
    if not is_enabled():
        return False
    now = now or timezone.now()
    car = pending_cars(now + timedelta(seconds=CHANNEL_POST_DELAY)).filter(pk=car_id).first()
    if car is None:
        return False
    # Бронь: из нескольких одновременных попыток отправит только первая
    if not Car.objects.filter(pk=car.pk, channel_posted_at__isnull=True).update(channel_posted_at=now):
        return False
    try:
        sent = post_car(car)
    except telegram.BotBlocked as exc:
        logger.error("Канал %s: бот не может публиковать (%s)", channel_id(), exc)
        sent = False
    if not sent:
        Car.objects.filter(pk=car.pk).update(channel_posted_at=None)
    return sent


def publish_pending(now=None):
    """Плановая рассылка: догоняет объявления, которые не ушли сразу."""
    if not is_enabled():
        return 0
    ids = list(pending_cars(now).order_by("published_at").values_list("pk", flat=True)[:MAX_POSTS_PER_RUN])
    return sum(1 for car_id in ids if publish_car(car_id, now))


def schedule_publish(car_id):
    """После сохранения объявления: ждём загрузки фото и публикуем в фоне."""
    if not is_enabled():
        return

    def run():
        try:
            publish_car(car_id)
        except Exception:
            logger.exception("Не удалось опубликовать объявление в канале")
        finally:
            close_old_connections()

    if getattr(settings, "ALERTS_RUN_INLINE", False):
        run()
        return
    timer = threading.Timer(CHANNEL_POST_DELAY, run)
    timer.daemon = True
    timer.start()
