# apps/core/services.py
import random
from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from django.conf import settings
from .models import Tree, WaterLog, UpgradeLog, Transaction, Staking,SpecialTree
from .tasks import schedule_water_expiry, schedule_stake_complete
from .utils.notify import notify

AUTO_WATER_PRICES   = {24: 50, 48: 90, 72: 120}
FERTILIZER_PRICES   = {1: 24, 2: 36, 3: 48, 4: 60, 5: 72}
UPGRADE_REQ_BRANCH  = {2: 5, 3: 12, 4: 30, 5: 75}


def water_tree(tree: Tree, user):
    now = timezone.now()
    tree.last_watered = now
    tree.save(update_fields=["last_watered"])
    WaterLog.objects.create(tree=tree, type="free")

    # Используем правильное квантование
    gain = (Decimal(tree.level) * Decimal("1")).quantize(Decimal("0.00000001"))
    
    # Удваиваем доход если есть удобрение
    if tree.fertilizer_expires and tree.fertilizer_expires > now:
        gain = (gain * Decimal("2")).quantize(Decimal("0.00000001"))
        
    user.balance_cf += gain
    user.save(update_fields=["balance_cf"])
    Transaction.objects.create(user=user, type="water", amount=gain, currency="CF")

    # Уведомляем пользователя
    notify(user, f"💧 Полив дерева принёс вам {gain} CF!")

    schedule_water_expiry.apply_async((tree.id,), eta=now + timedelta(hours=5))
    
    # Автоматически вызываем upgrade_tree
    total_branches = sum(log.branches for log in tree.upgrade_logs.all())
    if total_branches < 75:  # Блокируем после 75 веток
        upgrade_tree(tree, user)
        
    return gain


def auto_water_tree(tree: Tree, user, hours: int):
    if hours not in AUTO_WATER_PRICES:
        raise ValueError("Неверный срок авто‑полива")
    price = Decimal(AUTO_WATER_PRICES[hours]).quantize(Decimal("0.00000001"))

    if user.balance_cf < price:
        raise ValueError("Недостаточно CF")
    user.balance_cf -= price
    user.save(update_fields=["balance_cf"])

    tree.auto_water_expires = timezone.now() + timedelta(hours=hours)
    tree.save(update_fields=["auto_water_expires"])

    Transaction.objects.create(user=user, type="auto_water", amount=price, currency="CF")
    return price


def fertilize_tree(tree: Tree, user):
    price = Decimal(FERTILIZER_PRICES.get(tree.level, 24)).quantize(Decimal("0.00000001"))
    if user.balance_cf < price:
        raise ValueError("Недостаточно CF")
    user.balance_cf -= price
    user.save(update_fields=["balance_cf"])

    tree.fertilizer_expires = timezone.now() + timedelta(hours=24)
    tree.save(update_fields=["fertilizer_expires"])

    Transaction.objects.create(user=user, type="fertilize", amount=price, currency="CF")
    return price

def upgrade_tree(tree: Tree, user):
    new_branches = 1 if random.random() < 0.10 else 0
    total_branches = (
        sum(log.branches for log in tree.upgrade_logs.all()) + new_branches
    )

    new_level = tree.level
    for lvl, req in UPGRADE_REQ_BRANCH.items():
        if total_branches >= req and lvl > new_level:
            new_level = lvl

    if new_branches:
        UpgradeLog.objects.create(tree=tree, branches=new_branches, new_level=new_level)
    tree.level = new_level
    tree.save(update_fields=["level"])

    Transaction.objects.create(user=user, type="upgrade", amount=0, currency="CF")
    return {"branches": new_branches, "new_level": new_level}


def create_staking(user, amount_cf, days=7, bonus_percent=10):
    # Проверяем и квантуем значения
    amount_cf = Decimal(amount_cf).quantize(Decimal("0.00000001"))
    
    if user.balance_cf < amount_cf:
        raise ValueError("Недостаточно CF для стейкинга")
    user.balance_cf -= Decimal(amount_cf)
    user.save(update_fields=["balance_cf"])

    stake = Staking.objects.create(
        user=user, 
        duration_days=days, 
        bonus_percent=Decimal(bonus_percent).quantize(Decimal("0.01"))
    )

    schedule_stake_complete.apply_async((stake.id,), eta=stake.finishes_at)
    return stake

TON_TREE_PRICE_TON  = Decimal("1")      
NOT_TREE_PRICE_NOT  = Decimal("1000") 

def buy_special_tree(user, kind: str):
    # Проверяем, есть ли уже активное дерево этого типа
    existing_tree = SpecialTree.objects.filter(
        owner=user, 
        kind=kind, 
        is_active=True,
        expires_at__gt=timezone.now()
    ).first()
    
    # Если есть активное дерево, продлеваем его срок действия
    if existing_tree:
        if kind == SpecialTree.TON:
            if user.balance_ton < TON_TREE_PRICE_TON:
                raise ValueError("Недостаточно TON.")
            user.balance_ton -= TON_TREE_PRICE_TON
            currency, amount = "TON", TON_TREE_PRICE_TON
        elif kind == SpecialTree.NOT:
            if user.balance_not < NOT_TREE_PRICE_NOT:
                raise ValueError("Недостаточно NOT.")
            user.balance_not -= NOT_TREE_PRICE_NOT
            currency, amount = "NOT", NOT_TREE_PRICE_NOT
        else:
            raise ValueError("Неверный тип дерева.")
        
        # Продлеваем срок действия на 30 дней от текущей даты истечения
        if existing_tree.expires_at:
            existing_tree.expires_at = existing_tree.expires_at + timezone.timedelta(days=30)
        else:
            existing_tree.expires_at = timezone.now() + timezone.timedelta(days=30)
            
        existing_tree.save(update_fields=["expires_at"])
        user.save(update_fields=[f"balance_{currency.lower()}"])
        
        Transaction.objects.create(
            user=user, type=f"extend_{kind.lower()}_tree", amount=amount, currency=currency
        )
        return existing_tree
    
    # Если нет активного дерева, создаем новое
    if kind == SpecialTree.TON:
        if user.balance_ton < TON_TREE_PRICE_TON:
            raise ValueError("Недостаточно TON.")
        user.balance_ton -= TON_TREE_PRICE_TON
        currency, amount = "TON", TON_TREE_PRICE_TON
    elif kind == SpecialTree.NOT:
        if user.balance_not < NOT_TREE_PRICE_NOT:
            raise ValueError("Недостаточно NOT.")
        user.balance_not -= NOT_TREE_PRICE_NOT
        currency, amount = "NOT", NOT_TREE_PRICE_NOT
    else:
        raise ValueError("Неверный тип дерева.")

    user.save(update_fields=[f"balance_{currency.lower()}"])
    
    # Создаем новое дерево
    special = SpecialTree.objects.create(
        owner=user, 
        kind=kind,
        is_active=True,
        expires_at=timezone.now() + timezone.timedelta(days=30)
    )

    Transaction.objects.create(
        user=user, type=f"buy_{kind.lower()}_tree", amount=amount, currency=currency
    )
    return special