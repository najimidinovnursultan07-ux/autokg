"""
Администратор работает в кабинете салона «от его имени».

Кабинет (/api/dashboard/…) определяет салон через acting_dealer(request):
- менеджер салона — всегда свой салон (заголовок игнорируется, чужой салон недоступен);
- администратор — салон из заголовка X-Act-As-Dealer: <id салона>.
Без заголовка у администратора салона нет, и кабинет ему недоступен, как раньше.
Лимиты тарифа действуют одинаково для менеджера и администратора.
"""
from .permissions import is_admin, is_dealer

HEADER = "HTTP_X_ACT_AS_DEALER"


def acting_dealer(request):
    """Салон, в кабинете которого работает пользователь, или None."""
    if hasattr(request, "_acting_dealer"):
        return request._acting_dealer
    user = getattr(request, "user", None)
    dealer = None
    if is_dealer(user):
        dealer = user.dealer
    elif is_admin(user):
        raw = (request.META.get(HEADER) or "").strip()
        if raw.isdigit():
            from .models import Dealer

            dealer = Dealer.objects.filter(pk=int(raw)).select_related("city").first()
    request._acting_dealer = dealer
    return dealer


def acting_dealer_id(request):
    dealer = acting_dealer(request)
    return dealer.pk if dealer else None


def is_admin_acting(request):
    """Администратор в кабинете салона (для полосы «Вы в кабинете салона…»)."""
    return is_admin(getattr(request, "user", None)) and acting_dealer(request) is not None
