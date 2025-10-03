from django.contrib import admin
from django.db.models import Sum, Count, Avg, Case, When, DecimalField, F
from django.db.models.functions import TruncDate
from django.utils.html import format_html
from django.utils import timezone
from django.urls import path
from django.template.response import TemplateResponse

from .models import (
    User, Tree, WaterLog, UpgradeLog, Staking, Order, Transaction,
    SpecialTree, OrderCancelLog, Donation, AdSlot, AdPurchase
)
from .tasks import get_weekly_ad_income

class UserAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'username', 'tg_id', 'balance_cf', 'balance_ton',
        'balance_not', 'referral_code'
    )
    search_fields = ('username', 'tg_id', 'referral_code')
    list_filter = ('is_staff', 'is_active', 'date_joined')

class TreeAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'owner', 'level', 'last_watered',
        'auto_water_expires', 'fertilizer_expires'
    )
    list_filter = ('level', 'auto_water_expires', 'fertilizer_expires')
    search_fields = ('owner__username',)
    raw_id_fields = ('owner',)

class UpgradeLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'tree', 'branches', 'new_level', 'timestamp')
    list_filter = ('new_level', 'timestamp')
    date_hierarchy = 'timestamp'

class WaterLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'tree', 'type', 'timestamp')
    list_filter = ('type', 'timestamp')
    date_hierarchy = 'timestamp'

class StakingAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'user', 'started_at', 'duration_days',
        'bonus_percent', 'completed', 'finishes_at'
    )
    list_filter = ('completed', 'duration_days', 'bonus_percent', 'started_at')
    search_fields = ('user__username',)
    raw_id_fields = ('user',)
    date_hierarchy = 'started_at'

class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'seller', 'amount_cf', 'price_ton',
        'order_type', 'status', 'created_at', 'expires_at'
    )
    list_filter = ('status', 'order_type', 'created_at', 'expires_at')
    search_fields = ('seller__username',)
    raw_id_fields = ('seller',)
    date_hierarchy = 'created_at'

class OrderCancelLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'cancelled_at', 'refunded_amount')
    list_filter = ('cancelled_at',)
    date_hierarchy = 'cancelled_at'

class TransactionAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'type', 'amount', 'currency', 'timestamp')
    list_filter = ('type', 'currency', 'timestamp')
    search_fields = ('user__username',)
    raw_id_fields = ('user',)
    date_hierarchy = 'timestamp'

class SpecialTreeAdmin(admin.ModelAdmin):
    list_display = ('id', 'owner', 'kind', 'created_at')
    list_filter = ('kind', 'created_at')
    search_fields = ('owner__username',)
    raw_id_fields = ('owner',)
    date_hierarchy = 'created_at'

class DonationAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'amount_cf', 'created_at')
    search_fields = ('user__username',)
    list_filter = ('created_at',)

class AdSlotAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'price_cf', 'duration_h')
    search_fields = ('name',)
    list_filter = ('price_cf', 'duration_h')

class AdPurchaseAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'slot', 'purchased_at', 'expires_at')
    raw_id_fields = ('user', 'slot')
    search_fields = ('user__username',)
    list_filter = ('purchased_at', 'expires_at')

class FarmAdminSite(admin.AdminSite):
    site_header = 'Crypto Farm Administration'
    site_title = 'Crypto Farm Admin'
    index_title = 'Farm Management'
    
    def get_urls(self):
        urls = super().get_urls()
        my_urls = [
            path('analytics/', self.admin_view(self.analytics_view), name='analytics'),
        ]
        return my_urls + urls
    
    def get_app_list(self, request):
        app_list = super().get_app_list(request)
        app_list.append({
            'name': 'Analytics',
            'app_label': 'analytics',
            'models': [{
                'name': 'Farm Analytics',
                'object_name': 'analytics',
                'admin_url': '/farm-admin/analytics/',
                'view_only': True,
            }],
        })
        return app_list
    
    def analytics_view(self, request):
        user_stats = {
            'total_users': User.objects.count(),
            'active_users': User.objects.filter(
                transactions__timestamp__gte=timezone.now() - timezone.timedelta(days=7)
            ).distinct().count(),
            'users_with_tg': User.objects.filter(tg_id__isnull=False).count(),
            'total_trees': Tree.objects.count(),
            'avg_tree_level': round(
                Tree.objects.aggregate(avg_level=Avg('level'))['avg_level'] or 0, 2
            ),
        }
        
        economy_stats = {
            'total_cf_balance': User.objects.aggregate(total=Sum('balance_cf'))['total'] or 0,
            'total_ton_balance': User.objects.aggregate(total=Sum('balance_ton'))['total'] or 0,
            'total_not_balance': User.objects.aggregate(total=Sum('balance_not'))['total'] or 0,
            'orders_open': Order.objects.filter(status='open').count(),
            'orders_filled': Order.objects.filter(status='filled').count(),
            'avg_order_price': Order.objects.filter(status='filled').aggregate(
                avg_price=Avg('price_ton')
            )['avg_price'] or 0,
            'total_commission': Transaction.objects.filter(
                type='commission'
            ).aggregate(total=Sum('amount'))['total'] or 0,
        }
        
        ton_trees_count = SpecialTree.objects.filter(kind=SpecialTree.TON).count()
        not_trees_count = SpecialTree.objects.filter(kind=SpecialTree.NOT).count()
        special_tree_stats = {
            'ton_trees': ton_trees_count,
            'not_trees': not_trees_count,
            'ton_profit_per_tree': (
                get_weekly_ad_income(SpecialTree.TON) / max(ton_trees_count, 1)
            ),
            'not_profit_per_tree': (
                get_weekly_ad_income(SpecialTree.NOT) / max(not_trees_count, 1)
            ),
        }
        
        today = timezone.now().date()
        last_week = today - timezone.timedelta(days=7)
        
        transactions_by_day = Transaction.objects.filter(
            timestamp__gte=last_week
        ).values('currency').annotate(
            count=Count('id'),
            total=Sum('amount')
        )

        # Статистика по пассивному доходу (passive_water)
        passive_qs = Transaction.objects.filter(type='passive_water')
        total_passive = passive_qs.aggregate(total=Sum('amount'))['total'] or 0
        count_passive = passive_qs.count()
        passive_by_day = passive_qs.filter(
            timestamp__gte=last_week
        ).annotate(
            date=TruncDate('timestamp')
        ).values('date').annotate(
            daily_total=Sum('amount'),
            daily_count=Count('id')
        ).order_by('date')
        
        top_users = User.objects.annotate(
            transaction_count=Count('transactions')
        ).order_by('-transaction_count')[:5]
        top_users_data = [
            {
                'username': user.username,
                'transaction_count': user.transaction_count,
                'balance_cf': user.balance_cf,
                'balance_ton': user.balance_ton,
            } for user in top_users
        ]
        
        tree_levels = Tree.objects.values('level').annotate(
            count=Count('id')
        ).order_by('level')
        
        context = {
            **self.each_context(request),
            'title': 'Farm Analytics',
            'user_stats': user_stats,
            'economy_stats': economy_stats,
            'passive_water_stats': {
                'total_amount': total_passive,
                'transaction_count': count_passive,
                'by_day': list(passive_by_day),
            },
            'special_tree_stats': special_tree_stats,
            'transactions_by_day': transactions_by_day,
            'top_users': top_users_data,
            'tree_levels': tree_levels,
            'timestamp': timezone.now(),
        }
        return TemplateResponse(request, 'admin/analytics.html', context)

# Регистрация моделей на стандартном сайте
admin.site.register(User, UserAdmin)
admin.site.register(Tree, TreeAdmin)
admin.site.register(WaterLog, WaterLogAdmin)
admin.site.register(UpgradeLog, UpgradeLogAdmin)
admin.site.register(Staking, StakingAdmin)
admin.site.register(Order, OrderAdmin)
admin.site.register(OrderCancelLog, OrderCancelLogAdmin)
admin.site.register(Transaction, TransactionAdmin)
admin.site.register(SpecialTree, SpecialTreeAdmin)
admin.site.register(Donation, DonationAdmin)
admin.site.register(AdSlot, AdSlotAdmin)
admin.site.register(AdPurchase, AdPurchaseAdmin)

# Кастомная админка Farm
farm_admin_site = FarmAdminSite(name='farm_admin')
farm_admin_site.register(User, UserAdmin)
farm_admin_site.register(Tree, TreeAdmin)
farm_admin_site.register(WaterLog, WaterLogAdmin)
farm_admin_site.register(UpgradeLog, UpgradeLogAdmin)
farm_admin_site.register(Staking, StakingAdmin)
farm_admin_site.register(Order, OrderAdmin)
farm_admin_site.register(OrderCancelLog, OrderCancelLogAdmin)
farm_admin_site.register(Transaction, TransactionAdmin)
farm_admin_site.register(SpecialTree, SpecialTreeAdmin)
farm_admin_site.register(Donation, DonationAdmin)
farm_admin_site.register(AdSlot, AdSlotAdmin)
farm_admin_site.register(AdPurchase, AdPurchaseAdmin)
