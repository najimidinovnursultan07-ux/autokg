"""Подписки покупателей: подбор новых объявлений, снижение цен, команды бота."""
import logging
from datetime import timedelta
from html import escape
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import telegram
from .models import PriceWatch, SavedSearch, SearchMatch, TelegramChat

logger = logging.getLogger(__name__)

# Параметры каталога, которые можно сохранить в подписке (как в URL /catalog)
FILTER_KEYS = (
    "vehicle_type", "search", "brand", "model", "city", "dealer",
    "price_min", "price_max", "year_min", "year_max", "mileage_min", "mileage_max",
    "engine_type", "transmission", "drive_type", "body_type", "condition", "currency", "murabaha",
    "steering", "customs_cleared", "registered_kg", "exchange", "negotiable",
)
SEARCH_FIELDS = ("model__brand__name", "model__name", "city__name", "dealer__name", "description")
MAX_SUBSCRIPTIONS_PER_CHAT = 20
CARS_PER_MESSAGE = 10
UNCLAIMED_TTL = timedelta(days=2)


# ── Фильтры ────────────────────────────────────────────────────────────────

def clean_filters(raw):
    """Оставляет только известные параметры каталога с непустыми короткими значениями."""
    if not isinstance(raw, dict):
        return {}
    cleaned = {}
    for key in FILTER_KEYS:
        value = raw.get(key)
        if value is None or isinstance(value, (dict, list)):
            continue
        value = str(value).strip()[:100]
        if value:
            cleaned[key] = value
    return cleaned


def filter_cars(queryset, filters):
    from apps.cars.filters import CarFilter

    data = {k: v for k, v in filters.items() if k != "search"}
    queryset = CarFilter(data=data, queryset=queryset).qs
    for term in filters.get("search", "").split():
        condition = Q()
        for field in SEARCH_FIELDS:
            condition |= Q(**{f"{field}__icontains": term})
        queryset = queryset.filter(condition)
    return queryset


def ensure_title(title, filters):
    """Описание подписки приходит с сайта; если его нет — собираем простое из фильтров."""
    title = " ".join((title or "").split())[:200]
    if title:
        return title
    parts = []
    if filters.get("search"):
        parts.append(f"«{filters['search']}»")
    if filters.get("price_min"):
        parts.append(f"от {format_price(float(filters['price_min']), filters.get('currency'))}")
    if filters.get("price_max"):
        parts.append(f"до {format_price(float(filters['price_max']), filters.get('currency'))}")
    if filters.get("year_min"):
        parts.append(f"от {filters['year_min']} г.")
    return ", ".join(parts) or "Все новые объявления"


def filters_are_valid(filters):
    from apps.cars.filters import CarFilter
    from apps.cars.models import Car

    data = {k: v for k, v in filters.items() if k != "search"}
    return CarFilter(data=data, queryset=Car.objects.none()).is_valid()


# ── Форматирование ─────────────────────────────────────────────────────────

def site_url(path):
    return f"{settings.FRONTEND_URL.rstrip('/')}{path}"


def format_price(value, currency):
    amount = f"{int(value):,}".replace(",", " ")
    return f"${amount}" if currency == "USD" else f"{amount} сом"


def car_title(car):
    return f"{car.model.brand.name} {car.model.name} {car.year}"


def car_line(car):
    details = ", ".join(filter(None, [format_price(car.price, car.currency), car.city.name if car.city_id else ""]))
    return f'• <a href="{escape(site_url(f"/cars/{car.pk}"))}">{escape(car_title(car))}</a> — {escape(details)}'


# ── Команды бота ───────────────────────────────────────────────────────────

WELCOME = (
    "👋 Это бот уведомлений <b>AutoBuy</b>.\n\n"
    "Чтобы подписаться, откройте каталог на сайте, выберите фильтры и нажмите "
    "«Получать новые в Telegram». На странице объявления есть кнопка «Следить за ценой».\n\n"
    "/list — мои подписки\n/stop — отписаться от всего"
)


def get_chat(message):
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    obj, _ = TelegramChat.objects.update_or_create(
        chat_id=chat["id"],
        defaults={
            "username": (sender.get("username") or "")[:64],
            "first_name": (sender.get("first_name") or "")[:128],
            "is_blocked": False,
        },
    )
    return obj


def active_count(chat):
    return (
        chat.searches.filter(is_active=True).count()
        + chat.watches.filter(is_active=True).count()
    )


def claim(chat, payload):
    """Привязывает подписку из ссылки ?start=s_<токен> / w_<токен> к чату."""
    kind, _, token = payload.partition("_")
    model = {"s": SavedSearch, "w": PriceWatch}.get(kind)
    if not model or not token:
        return WELCOME
    item = model.objects.select_related("chat").filter(token=token, is_active=True).first()
    if item is None:
        return "Ссылка устарела. Вернитесь на сайт и нажмите кнопку подписки ещё раз."
    if item.chat_id and item.chat_id != chat.pk:
        return "Эта ссылка уже использована в другом чате. Нажмите кнопку подписки на сайте ещё раз."
    if item.chat_id is None:
        if active_count(chat) >= MAX_SUBSCRIPTIONS_PER_CHAT:
            return f"У вас уже {MAX_SUBSCRIPTIONS_PER_CHAT} подписок. Удалите лишние через /list."
        item.chat = chat
        if model is SavedSearch:
            item.subscribed_at = timezone.now()
            item.save(update_fields=["chat", "subscribed_at"])
        else:
            item.save(update_fields=["chat"])
    if model is SavedSearch:
        return (
            f"✅ Подписка оформлена: <b>{escape(item.title)}</b>\n\n"
            "Пришлю новые объявления, как только они появятся. Все подписки — /list"
        )
    car = item.car
    return (
        f"✅ Слежу за ценой: <b>{escape(car_title(car))}</b> — сейчас "
        f"{escape(format_price(item.last_price, item.currency))}.\n\n"
        "Напишу, если цена снизится или объявление снимут с продажи. Все подписки — /list"
    )


def list_subscriptions(chat):
    searches = list(chat.searches.filter(is_active=True))
    watches = list(chat.watches.filter(is_active=True).select_related("car__model__brand"))
    if not searches and not watches:
        return "У вас нет активных подписок.\n\n" + WELCOME, None
    lines, buttons = ["<b>Ваши подписки:</b>"], []
    for i, search in enumerate(searches, 1):
        lines.append(f"🔎 {i}. {escape(search.title)}")
        buttons.append([{"text": f"❌ Поиск {i}", "callback_data": f"del:s:{search.pk}"}])
    for i, watch in enumerate(watches, 1):
        lines.append(f"💰 {i}. {escape(car_title(watch.car))}")
        buttons.append([{"text": f"❌ Цена {i}", "callback_data": f"del:w:{watch.pk}"}])
    return "\n".join(lines), buttons


def stop_all(chat):
    chat.searches.filter(is_active=True).update(is_active=False)
    chat.watches.filter(is_active=True).update(is_active=False)
    return "Вы отписались от всех уведомлений. Подписаться снова можно на сайте."


def handle_message(message):
    text = (message.get("text") or "").strip()
    if not text.startswith("/") or "id" not in (message.get("chat") or {}):
        return
    chat = get_chat(message)
    command, _, argument = text.partition(" ")
    command = command.split("@")[0].lower()
    buttons = None
    logger.info("Бот уведомлений: чат %s, команда %s%s", chat.pk, command, " (ссылка)" if argument.strip() else "")
    if command == "/start":
        reply = claim(chat, argument.strip()) if argument.strip() else WELCOME
    elif command == "/list":
        reply, buttons = list_subscriptions(chat)
    elif command == "/stop":
        reply = stop_all(chat)
    else:
        reply = WELCOME
    telegram.send_message(chat.chat_id, reply, buttons)


def handle_callback(callback):
    data = callback.get("data") or ""
    message = callback.get("message") or {}
    chat = TelegramChat.objects.filter(chat_id=(message.get("chat") or {}).get("id")).first()
    answer = "Готово"
    parts = data.split(":")
    if chat and len(parts) == 3 and parts[0] == "del" and parts[2].isdigit():
        manager = {"s": chat.searches, "w": chat.watches}.get(parts[1])
        if manager is not None:
            manager.filter(pk=int(parts[2])).update(is_active=False)
            answer = "Подписка удалена"
        text, buttons = list_subscriptions(chat)
        telegram.call("editMessageText", {
            "chat_id": chat.chat_id,
            "message_id": message.get("message_id"),
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": buttons or []},
        })
    telegram.call("answerCallbackQuery", {"callback_query_id": callback.get("id"), "text": answer})


def handle_update(update):
    try:
        if "message" in update:
            handle_message(update["message"])
        elif "callback_query" in update:
            handle_callback(update["callback_query"])
    except telegram.BotBlocked as exc:
        chat_id = ((update.get("message") or {}).get("chat") or {}).get("id")
        if chat_id:
            mark_blocked(TelegramChat.objects.filter(chat_id=chat_id).first(), str(exc))


def mark_blocked(chat, reason=""):
    """
    Telegram не даёт писать в чат (бот заблокирован, чат удалён). Подписки НЕ удаляем:
    рассылка пропускает такой чат, а когда человек снова напишет боту, всё продолжит работать.
    """
    if chat is None:
        return
    logger.warning("Бот уведомлений: чат %s недоступен (%s)", chat.pk, reason or "без описания")
    chat.is_blocked = True
    chat.save(update_fields=["is_blocked"])


# ── Периодическая рассылка ─────────────────────────────────────────────────

def claim_new_matches(search, cars):
    """
    Бронирует объявления за подпиской (уникальная пара search+car в базе).
    Одно сохранение объявления может вызвать несколько проверок одновременно —
    отправит только та, что первой забронировала.
    """
    claimed = []
    for car in cars:
        try:
            with transaction.atomic():
                SearchMatch.objects.create(search=search, car=car)
            claimed.append(car)
        except IntegrityError:
            pass
    return claimed


def notify_search(search, public_cars):
    since = search.subscribed_at or search.created_at
    candidates = list(
        filter_cars(public_cars, search.filters)
        .filter(published_at__gt=since)
        .exclude(pk__in=SearchMatch.objects.filter(search=search).values("car_id"))
        .order_by("-published_at")
    )
    cars = claim_new_matches(search, candidates)
    if not cars:
        return 0
    lines = [f"🔔 Новые объявления по подписке «<b>{escape(search.title)}</b>»:", ""]
    lines += [car_line(car) for car in cars[:CARS_PER_MESSAGE]]
    if len(cars) > CARS_PER_MESSAGE:
        link = site_url(f"/catalog?{urlencode(search.filters)}")
        lines += ["", f'И ещё {len(cars) - CARS_PER_MESSAGE}: <a href="{escape(link)}">смотреть все</a>']
    try:
        sent = telegram.send_message(search.chat.chat_id, "\n".join(lines))
    except telegram.BotBlocked:
        SearchMatch.objects.filter(search=search, car__in=cars).delete()
        raise
    if sent is None:
        # сеть или Telegram недоступны — снимаем бронь, попробуем в следующий раз
        SearchMatch.objects.filter(search=search, car__in=cars).delete()
        return 0
    return len(cars)


def notify_watch(watch, public_ids):
    """
    Каждое изменение сначала «забираем» условным UPDATE (по старому значению),
    и только успешный UPDATE отправляет сообщение — без дублей при параллельных проверках.
    """
    car = watch.car
    url = escape(site_url(f"/cars/{car.pk}"))
    title = escape(car_title(car))
    if car.pk not in public_ids:
        if not PriceWatch.objects.filter(pk=watch.pk, is_active=True).update(is_active=False):
            return 0
        watch.is_active = False
        telegram.send_message(
            watch.chat.chat_id,
            f'🚫 Объявление <a href="{url}">{title}</a> снято с продажи. Слежение остановлено.',
        )
        return 1
    if car.price == watch.last_price and car.currency == watch.currency:
        return 0
    old_price, old_currency = watch.last_price, watch.currency
    claimed = PriceWatch.objects.filter(
        pk=watch.pk, is_active=True, last_price=old_price, currency=old_currency
    ).update(last_price=car.price, currency=car.currency)
    if not claimed:
        return 0
    watch.last_price, watch.currency = car.price, car.currency
    if car.currency == old_currency and car.price < old_price:
        old, new = format_price(old_price, old_currency), format_price(car.price, car.currency)
        telegram.send_message(
            watch.chat.chat_id,
            f'📉 Цена снижена: <a href="{url}">{title}</a>\n<s>{escape(old)}</s> → <b>{escape(new)}</b>',
        )
        return 1
    return 0


def run_alerts(now=None):
    """Вызывается по расписанию (GitHub Actions каждые 30 минут)."""
    from apps.cars.views import public_cars_queryset

    now = now or timezone.now()
    result = {"searches": 0, "cars_sent": 0, "price_messages": 0, "blocked": 0}
    if not telegram.is_configured():
        result["skipped"] = "TELEGRAM_ALERTS_BOT_TOKEN не задан"
        return result

    # Ссылки, по которым так и не нажали «Старт», не копим
    SavedSearch.objects.filter(chat__isnull=True, created_at__lt=now - UNCLAIMED_TTL).delete()
    PriceWatch.objects.filter(chat__isnull=True, created_at__lt=now - UNCLAIMED_TTL).delete()

    public_cars = public_cars_queryset().prefetch_related(None)
    searches = SavedSearch.objects.filter(is_active=True, chat__isnull=False, chat__is_blocked=False).select_related("chat")
    blocked = set()
    for search in searches:
        if search.chat_id in blocked:
            continue
        try:
            with transaction.atomic():
                result["cars_sent"] += notify_search(search, public_cars)
            result["searches"] += 1
        except telegram.BotBlocked as exc:
            mark_blocked(search.chat, str(exc))
            blocked.add(search.chat_id)
            result["blocked"] += 1

    watches = list(
        PriceWatch.objects.filter(is_active=True, chat__isnull=False, chat__is_blocked=False)
        .select_related("chat", "car__model__brand")
    )
    public_ids = set(public_cars.filter(pk__in=[w.car_id for w in watches]).values_list("pk", flat=True))
    for watch in watches:
        if watch.chat_id in blocked:
            continue
        try:
            result["price_messages"] += notify_watch(watch, public_ids)
        except telegram.BotBlocked as exc:
            mark_blocked(watch.chat, str(exc))
            blocked.add(watch.chat_id)
            result["blocked"] += 1

    from .channel import publish_pending

    result["channel_posts"] = publish_pending(now)
    return result


# ── Мгновенные уведомления при изменении объявления ────────────────────────

WATCHED_FIELDS = {"price", "currency", "status", "published_at", "expires_at", "dealer", "model", "city"}


def notify_for_car(car_id):
    """
    Объявление опубликовали или изменили (цена, статус): сразу пишем подписчикам,
    не дожидаясь рассылки по расписанию.
    """
    from apps.cars.views import public_cars_queryset

    if not telegram.is_configured():
        return
    public_cars = public_cars_queryset().prefetch_related(None)
    is_public = public_cars.filter(pk=car_id).exists()

    if is_public:
        searches = SavedSearch.objects.filter(
            is_active=True, chat__isnull=False, chat__is_blocked=False
        ).select_related("chat")
        for search in searches:
            if not filter_cars(public_cars.filter(pk=car_id), search.filters).exists():
                continue
            try:
                with transaction.atomic():
                    notify_search(search, public_cars)
            except telegram.BotBlocked as exc:
                mark_blocked(search.chat, str(exc))

    watches = PriceWatch.objects.filter(
        car_id=car_id, is_active=True, chat__isnull=False, chat__is_blocked=False
    ).select_related("chat", "car__model__brand")
    for watch in watches:
        try:
            notify_watch(watch, {watch.car_id} if is_public else set())
        except telegram.BotBlocked as exc:
            mark_blocked(watch.chat, str(exc))


def collect_deleted_car_watchers(car):
    """Перед удалением объявления запоминаем, кому сообщить (подписки удалятся каскадом)."""
    if not telegram.is_configured():
        return []
    watches = PriceWatch.objects.filter(
        car=car, is_active=True, chat__isnull=False, chat__is_blocked=False
    ).select_related("chat")
    title = escape(car_title(car))
    return [
        (watch.chat_id, watch.chat.chat_id, f"🚫 Объявление <b>{title}</b> снято с продажи. Слежение остановлено.")
        for watch in watches
    ]


def send_deleted_car_messages(messages):
    for chat_pk, chat_id, text in messages:
        try:
            telegram.send_message(chat_id, text)
        except telegram.BotBlocked as exc:
            mark_blocked(TelegramChat.objects.filter(pk=chat_pk).first(), str(exc))


def run_in_background(func, *args):
    """Отправка в отдельном потоке, чтобы салон не ждал ответа Telegram при сохранении."""
    import threading

    from django.db import close_old_connections

    def run():
        try:
            func(*args)
        except Exception:
            logger.exception("Не удалось отправить уведомления подписчикам")
        finally:
            close_old_connections()

    if getattr(settings, "ALERTS_RUN_INLINE", False):
        run()
    else:
        threading.Thread(target=run, daemon=True).start()


def notify_for_car_in_background(car_id):
    run_in_background(notify_for_car, car_id)
