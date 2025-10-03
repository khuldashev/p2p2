from rest_framework import serializers
from .models import User, Tree, WaterLog, UpgradeLog, Staking, Order, Transaction,SpecialTree,Donation,AdSlot,AdPurchase
from django.conf import settings
from decimal import Decimal
from django.utils import timezone

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id','tg_id','username','balance_cf','balance_ton','balance_not','referral_code','referred_by']

class TreeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tree
        fields = ['id','owner','level','last_watered','auto_water_expires','fertilizer_expires']

class WaterLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = WaterLog
        fields = ['id','tree','type','timestamp']

class UpgradeLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = UpgradeLog
        fields = ['id','tree','branches','new_level','timestamp']

class StakingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Staking
        fields = ['id','user','started_at','duration_days','bonus_percent','completed']

class OrderSerializer(serializers.ModelSerializer):
    seller = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False)
    
    class Meta:
        model = Order
        fields = ['id','seller','amount_cf','price_ton','order_type','status','created_at','expires_at']
        read_only_fields = ['status', 'created_at', 'expires_at', 'seller']

    def validate_amount_cf(self, value):
        if value <= 0:
            raise serializers.ValidationError('amount_cf must be greater than zero')
        return value

    def validate_price_ton(self, value):
        if value <= 0:
            raise serializers.ValidationError('price_ton must be greater than zero')
        
        # Проверка, что цена не превышает текущую цену CF
        current_price = Decimal(getattr(settings, 'CURRENT_CF_PRICE', 0.01))
        if value > current_price:
            raise serializers.ValidationError(f'price_ton cannot exceed current CF price: {current_price} TON')
            
        return value

class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = ['id','user','type','amount','currency','timestamp']


class SpecialTreeSerializer(serializers.ModelSerializer):
    days_left = serializers.SerializerMethodField()
    
    class Meta:
        model  = SpecialTree
        fields = ("id", "kind", "created_at", "expires_at", "is_active", "days_left")
    
    def get_days_left(self, obj):
        if not obj.expires_at:
            return None
        
        if obj.expires_at <= timezone.now():
            return 0
            
        days = (obj.expires_at - timezone.now()).days
        return days if days > 0 else 0
    
class DonationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Donation
        fields = ('id', 'amount_cf', 'created_at')

class AdSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdSlot
        fields = ('id', 'name', 'price_cf', 'duration_h')

class AdPurchaseSerializer(serializers.ModelSerializer):
    slot = AdSlotSerializer(read_only=True)
    slot_id = serializers.PrimaryKeyRelatedField(
        queryset=AdSlot.objects.all(), source='slot', write_only=True
    )

    class Meta:
        model = AdPurchase
        fields = ('id', 'slot', 'slot_id', 'purchased_at', 'expires_at')


class UserProfileSerializer(serializers.ModelSerializer):
    referrals_count = serializers.IntegerField(
        source='referrals.count', read_only=True
    )

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'balance_cf',
            'balance_ton',
            'balance_not',
            'referral_code',
            'referrals_count',
        ]
        read_only_fields = fields