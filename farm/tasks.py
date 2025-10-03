from celery import shared_task
from django.utils import timezone
from .models import Tree, Order, Staking, Transaction
from django.conf import settings
from telegram import Bot
from django.core.cache import cache
from decimal import Decimal
from django.core.cache import cache        
from .utils.notify import notify
from .models import SpecialTree
import logging
from django.utils import timezone
from datetime import timedelta

def _bot():
    return Bot(token=settings.TG_BOT_TOKEN)

def get_weekly_ad_income(kind):
    return Decimal("100") if kind == SpecialTree.TON else Decimal("1000")


@shared_task
def schedule_water_expiry(tree_id):
    tree = Tree.objects.get(id=tree_id)
    user = tree.owner
    now = timezone.now()

    # Agar auto_water yoqilmagan bo'lsa yoki tugagan bo'lsa, free-water tugagan
    free_end = tree.last_watered + timedelta(hours=5) if tree.last_watered else None
    auto_end = tree.auto_water_expires

    free_expired = free_end and free_end <= now

    auto_expired = auto_end and auto_end <= now

    if settings.SMS_ENABLED and (free_expired or auto_expired):
        message = "Полив остановлен, полей дерево, чтобы активировать добычу монет"
        # SMS jo'natish
        send_sms(user.phone_number, message)


def _cancel_order(order):
    order.status = "cancelled"
    order.save(update_fields=["status"])

    order.seller.balance_cf += order.amount_cf
    order.seller.save(update_fields=["balance_cf"])

    if order.seller.tg_id:
        _bot().send_message(
            chat_id=order.seller.tg_id,
            text=f"⏰ Ордер #{order.id} истёк и был отменён. CF возвращены на баланс."
        )

@shared_task
def expire_order(order_id):
    try:
        order = Order.objects.get(id=order_id, status="open")
        if order.expires_at <= timezone.now():
            _cancel_order(order)
    except Order.DoesNotExist:
        pass


@shared_task
def order_timeout():
    from .models import Order
    from django.utils import timezone

    now = timezone.now()
    expired_orders = Order.objects.filter(status='open', expires_at__lte=now)

    for order in expired_orders:
        user = order.seller
        order.status = 'expired'
        order.save(update_fields=['status'])
        if settings.SMS_ENABLED:
            message = "Срок действия Вашего ордера истёк."
            send_sms(user.phone_number, message)


@shared_task
def schedule_stake_complete(stake_id):
    try:
        stake = Staking.objects.get(id=stake_id, completed=False)
        stake.completed = True
        stake.save(update_fields=["completed"])

        bonus = stake.user.balance_cf * (stake.bonus_percent / 100)
        stake.user.balance_cf += bonus
        stake.user.save(update_fields=["balance_cf"])

        if stake.user.tg_id:
            _bot().send_message(
                chat_id=stake.user.tg_id,
                text=f"🎉 Ваш стейкинг завершён. Начислен бонус {stake.bonus_percent}%: {bonus:.2f} CF."
            )
    except Staking.DoesNotExist:
        pass

@shared_task
def distribute_ad_profit():
    settings_value = cache.get_or_set("next_profit_kind", SpecialTree.TON)
    next_kind      = SpecialTree.NOT if settings_value == SpecialTree.TON else SpecialTree.TON

    # Учитываем только активные деревья с неистекшим сроком действия
    holders = (
        SpecialTree.objects
        .filter(
            kind=settings_value, 
            is_active=True,
            expires_at__gt=timezone.now()
        )
        .select_related("owner")
    )
    
    if not holders.exists():
        cache.set("next_profit_kind", next_kind)
        return

    total_profit = get_weekly_ad_income(settings_value)
    share = (total_profit / holders.count()).quantize(Decimal("0.00000001"))

    for s in holders:
        if settings_value == SpecialTree.TON:
            s.owner.balance_ton += share
            s.owner.save(update_fields=["balance_ton"])
        else:
            s.owner.balance_not += share
            s.owner.save(update_fields=["balance_not"])

        notify(s.owner, f"🎁 {share} {settings_value} weekly profit credited!")

    cache.set("next_profit_kind", next_kind)

@shared_task
def log_commission_transfer(amount, order_id):
    """
    Логирует перевод комиссии на системный кошелек.
    В будущем здесь может быть интеграция с блокчейн-API для проверки
    статуса транзакции.
    """
    try:
        order = Order.objects.get(id=order_id)
        system_wallet = getattr(settings, 'SYSTEM_TON_WALLET', '')
        
        logger = logging.getLogger(__name__)
        logger.info(
            f"Commission transfer logged: {amount} TON from order #{order_id} "
            f"to system wallet {system_wallet}"
        )
        
    except Order.DoesNotExist:
        pass
    except Exception as e:
        logger.error(f"Error logging commission transfer: {str(e)}")

@shared_task
def deactivate_expired_special_trees():
    """
    Проверяет и деактивирует просроченные специальные деревья
    """
    now = timezone.now()
    expired_trees = SpecialTree.objects.filter(
        is_active=True, 
        expires_at__lt=now
    ).select_related("owner")
    
    logger = logging.getLogger(__name__)
    logger.info(f"Проверка на просроченные деревья: найдено {expired_trees.count()} дерева/деревьев")
    
    for tree in expired_trees:
        tree.is_active = False
        tree.save(update_fields=["is_active"])
        
        # Уведомляем пользователя
        notify(tree.owner, f"⚠️ Ваше {tree.get_kind_display()} истекло. Для продолжения получения прибыли, пожалуйста, продлите его.")
        
        logger.info(f"Деактивировано {tree.get_kind_display()} пользователя {tree.owner.username} (ID: {tree.owner.id})")


LEVEL_YIELD = {
    1: Decimal('1'),
    2: Decimal('1.5'),
    3: Decimal('2'),
    4: Decimal('2.5'),
    5: Decimal('3'),
}

@shared_task
def distribute_passive_cf():
    now = timezone.now()
    one_hour_ago = now - timedelta(hours=1)
    five_hours_ago = now - timedelta(hours=5)

    free_active = Tree.objects.filter(
        auto_water_expires__isnull=True,
        last_watered__gte=five_hours_ago
    )

    auto_active = Tree.objects.filter(
        auto_water_expires__gt=now
    )

    active_trees = free_active.union(auto_active)

    for tree in active_trees:
        user = tree.owner

        base = LEVEL_YIELD.get(tree.level, Decimal(tree.level))
        if tree.fertilizer_expires and tree.fertilizer_expires > now:
            base *= 2

        gain = base.quantize(Decimal('0.00000001'))

        user.balance_cf += gain
        user.save(update_fields=['balance_cf'])

        # Tranzaksiya logi
        Transaction.objects.create(
            user=user,
            type='passive_water',
            amount=gain,
            currency='CF'
        )