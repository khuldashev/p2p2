from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone


class User(AbstractUser):
    tg_id          = models.BigIntegerField(unique=True, null=True, blank=True)
    balance_cf     = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    balance_ton    = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    balance_not    = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    referral_code  = models.CharField(max_length=20, blank=True, null=True)
    referred_by    = models.ForeignKey(
        "self", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="referrals"
    )

    def __str__(self):
        return f"{self.username} ({self.id})"
    

class Tree(models.Model):
    owner               = models.ForeignKey(User, related_name="trees", on_delete=models.CASCADE)
    level               = models.PositiveSmallIntegerField(default=1)
    last_watered        = models.DateTimeField(null=True, blank=True)
    auto_water_expires  = models.DateTimeField(null=True, blank=True)
    fertilizer_expires  = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["owner"])]

    def __str__(self):
        return f"Tree#{self.id} lvl:{self.level} owner:{self.owner_id}"
    

class WaterLog(models.Model):
    tree      = models.ForeignKey(Tree, related_name="water_logs", on_delete=models.CASCADE)
    type      = models.CharField(max_length=10, choices=[("free", "Free"), ("auto", "Auto")])
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"WaterLog#{self.id} tree:{self.tree_id} type:{self.type} timestamp:{self.timestamp}"
    
class UpgradeLog(models.Model):
    tree        = models.ForeignKey(Tree, related_name="upgrade_logs", on_delete=models.CASCADE)
    branches    = models.PositiveIntegerField()
    new_level   = models.PositiveSmallIntegerField()
    timestamp   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"UpgradeLog#{self.id} tree:{self.tree_id} branches:{self.branches} new_level:{self.new_level} timestamp:{self.timestamp}"
    

class Staking(models.Model):
    user            = models.ForeignKey(User, related_name="staking", on_delete=models.CASCADE)
    started_at      = models.DateTimeField(auto_now_add=True)
    duration_days   = models.PositiveSmallIntegerField(default=7)
    bonus_percent   = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    completed       = models.BooleanField(default=False)

    @property
    def finishes_at(self):
        return self.started_at + timezone.timedelta(days=self.duration_days)
    

class Order(models.Model):
    SELL = "sell"
    BUY  = "buy"
    TYPE_CHOICES = [(SELL, "Sell"), (BUY, "Buy")]

    seller      = models.ForeignKey(User, related_name="sell_orders", on_delete=models.CASCADE)
    amount_cf   = models.DecimalField(max_digits=20, decimal_places=8)
    price_ton   = models.DecimalField(max_digits=20, decimal_places=8)
    order_type  = models.CharField(max_length=4, choices=TYPE_CHOICES, default=SELL)
    status      = models.CharField(max_length=10, default="open")
    created_at  = models.DateTimeField(auto_now_add=True)
    expires_at  = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["order_type"]),
            models.Index(fields=["expires_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.expires_at:
            self.expires_at = timezone.now() + timezone.timedelta(days=3)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Order#{self.id} {self.order_type.upper()} {self.amount_cf}CF @ {self.price_ton}TON ({self.status})"
    
class OrderCancelLog(models.Model):
    order           = models.OneToOneField(Order, related_name="cancel_log", on_delete=models.CASCADE)
    cancelled_at    = models.DateTimeField(auto_now_add=True)
    refunded_amount = models.DecimalField(max_digits=20, decimal_places=8, editable=False)

    def save(self, *args, **kwargs):
        self.refunded_amount = self.order.amount_cf
        super().save(*args, **kwargs)


class Transaction(models.Model):
    user      = models.ForeignKey(User, related_name="transactions", on_delete=models.CASCADE)
    type      = models.CharField(max_length=20)
    amount    = models.DecimalField(max_digits=20, decimal_places=8)
    currency  = models.CharField(max_length=4, choices=[("CF", "CF"), ("TON", "TON"), ("NOT", "NOT")])
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-timestamp",)


class SpecialTree(models.Model):
    TON  = "TON"
    NOT  = "NOT"
    KIND_CHOICES = [(TON, "TON‑tree"), (NOT, "NOT‑tree")]

    owner      = models.ForeignKey(User, related_name="special_trees", on_delete=models.CASCADE)
    kind       = models.CharField(max_length=3, choices=KIND_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active  = models.BooleanField(default=True)

    class Meta:
        unique_together = ("owner", "kind")
        
    def __str__(self):
        return f"{self.kind}-tree owner:{self.owner_id}"
        
    def save(self, *args, **kwargs):
        if not self.expires_at and not self.id:
            self.expires_at = timezone.now() + timezone.timedelta(days=30)
        super().save(*args, **kwargs)


class Donation(models.Model):
    user = models.ForeignKey(
        'User', on_delete=models.CASCADE, related_name='donations'
    )
    amount_cf = models.DecimalField(max_digits=20, decimal_places=8)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Donation#{self.id} {self.amount_cf} CF by {self.user.username}"


class AdSlot(models.Model):
    name = models.CharField(max_length=50)
    price_cf = models.DecimalField(max_digits=20, decimal_places=8)
    duration_h = models.PositiveIntegerField()

    def __str__(self):
        return f"AdSlot {self.name}: {self.price_cf} CF for {self.duration_h}h"


class AdPurchase(models.Model):
    user = models.ForeignKey(
        'User', on_delete=models.CASCADE, related_name='ad_purchases'
    )
    slot = models.ForeignKey(
        AdSlot, on_delete=models.CASCADE, related_name='purchases'
    )
    purchased_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"AdPurchase#{self.id} slot:{self.slot.name} by {self.user.username}"  






