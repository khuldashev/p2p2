from decimal import Decimal, ROUND_DOWN, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, IsAdminUser, AllowAny
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from django.shortcuts import get_object_or_404
from django.conf import settings
from django.db.models import Count, Sum, Avg, F, Q, Case, When, DecimalField
from django.db.models.functions import TruncDate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework_simplejwt.tokens import RefreshToken
import hashlib
import hmac
import base64
import json
import time
import urllib.parse
from datetime import datetime
import logging

from .models import Tree, Order, Transaction, OrderCancelLog, User, SpecialTree,Donation,AdSlot,AdPurchase
from .serializers import TreeSerializer, OrderSerializer, TransactionSerializer,SpecialTreeSerializer,DonationSerializer,AdSlotSerializer,AdPurchaseSerializer,UserProfileSerializer
from .services import water_tree,auto_water_tree,fertilize_tree,create_staking,upgrade_tree
from .tasks import expire_order, get_weekly_ad_income
from .services import buy_special_tree
from .serializers import SpecialTreeSerializer
from .utils.notify import notify
from datetime import datetime, timedelta




common_throttles = [AnonRateThrottle, UserRateThrottle]


class TreeList(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def get(self, request):
        trees = Tree.objects.filter(owner=request.user)
        return Response(TreeSerializer(trees, many=True).data)

    def post(self, request):
        ser = TreeSerializer(data=request.data)
        if ser.is_valid():
            ser.save(owner=request.user)
            return Response(ser.data, status=status.HTTP_201_CREATED)
        return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)


class TreeDetail(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def get(self, request, pk):
        tree = get_object_or_404(Tree, pk=pk, owner=request.user)
        return Response(TreeSerializer(tree).data)

    def put(self, request, pk):
        tree = get_object_or_404(Tree, pk=pk, owner=request.user)
        ser  = TreeSerializer(tree, data=request.data, partial=True)
        if ser.is_valid():
            ser.save()
            return Response(ser.data)
        return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        get_object_or_404(Tree, pk=pk, owner=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TreeWater(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def post(self, request, pk):
        with transaction.atomic():
            # Блокируем дерево и пользователя
            user = User.objects.select_for_update().get(pk=request.user.pk)
            tree = get_object_or_404(Tree.objects.select_for_update(), pk=pk, owner=user)
            
            try:
                gained = water_tree(tree, user)
                return Response({"status": "watered", "gained_cf": gained})
            except ValueError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

class OrderList(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles
    pagination_class   = LimitOffsetPagination

    def get(self, request):
        qs = Order.objects.filter(status="open")
        if (order_type := request.query_params.get("type")) in {"sell", "buy"}:
            qs = qs.filter(order_type=order_type)

        if (min_p := request.query_params.get("min_price")):
            qs = qs.filter(price_ton__gte=Decimal(min_p))
        if (max_p := request.query_params.get("max_price")):
            qs = qs.filter(price_ton__lte=Decimal(max_p))

        if (ordering := request.query_params.get("ordering")) in {
            "price_ton", "-price_ton", "amount_cf", "-amount_cf"
        }:
            qs = qs.order_by(ordering)

        paginator = LimitOffsetPagination()
        page      = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(OrderSerializer(page, many=True).data)


    def post(self, request):
        ser = OrderSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)

        data   = ser.validated_data
        amount = data["amount_cf"]
        otype  = data.get("order_type", Order.SELL)

        with transaction.atomic():
            # Блокируем запись пользователя для предотвращения гонок
            user = User.objects.select_for_update().get(pk=request.user.pk)
            
            if otype == Order.SELL:
                if user.balance_cf < amount:
                    return Response({"detail": "Недостаточно CF"}, status=status.HTTP_400_BAD_REQUEST)
                user.balance_cf -= amount
            else:  
                ton_required = (data["price_ton"] * amount).quantize(Decimal("0.00000001"))
                if user.balance_ton < ton_required:
                    return Response({"detail": "Недостаточно TON"}, status=status.HTTP_400_BAD_REQUEST)
                user.balance_ton -= ton_required

            user.save(update_fields=["balance_cf", "balance_ton"])
            order = ser.save(seller=user)
            Transaction.objects.create(
                user=user, type="order_create", amount=amount, currency="CF"
            )
            expire_order.apply_async((order.id,), eta=order.expires_at)

        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)



class OrderDetail(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk, status="open")

        if order.expires_at <= timezone.now():
            return Response({"detail": "Order expired"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # Блокируем записи для предотвращения гонок
            buyer = User.objects.select_for_update().get(pk=request.user.pk)
            order = Order.objects.select_for_update().get(pk=pk, status="open")
            seller = User.objects.select_for_update().get(pk=order.seller.pk)
            
            amount_cf    = order.amount_cf
            total_ton    = (order.price_ton * amount_cf).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
            commission   = (total_ton * Decimal("0.03")).quantize(Decimal("0.00000001"))
            seller_gain  = total_ton - commission

            if buyer.balance_ton < total_ton:
                return Response({"detail": "Недостаточно TON"}, status=status.HTTP_400_BAD_REQUEST)

            buyer.balance_ton  -= total_ton
            buyer.balance_cf   += amount_cf
            seller.balance_ton += seller_gain

            buyer.save(update_fields=["balance_ton", "balance_cf"])
            seller.save(update_fields=["balance_ton"])

            # Перевод комиссии на системный кошелек, если он указан
            system_wallet = getattr(settings, 'SYSTEM_TON_WALLET', None)
            if system_wallet:
                notify(order.seller, f"💰 Ваш ордер #{order.id} был исполнен. Получено {seller_gain} TON (комиссия {commission} TON).")
                notify(buyer, f"✅ Вы купили {amount_cf} CF за {total_ton} TON.")
                
                # Фиксируем комиссию в системе (реальный перевод TON будет выполнен вручную админом)
                Transaction.objects.create(
                    user=None,  # Системная транзакция
                    type="system_commission", 
                    amount=commission, 
                    currency="TON"
                )
                
                # Отложенная задача для логирования перевода
                from .tasks import log_commission_transfer
                log_commission_transfer.delay(commission, order.id)

            order.status = "filled"
            order.save(update_fields=["status"])

            Transaction.objects.bulk_create([
                Transaction(user=buyer,          type="buy",        amount=amount_cf,  currency="CF"),
                Transaction(user=buyer,          type="spend",      amount=total_ton,  currency="TON"),
                Transaction(user=order.seller,   type="sell",       amount=seller_gain,currency="TON"),
                Transaction(user=order.seller,   type="commission", amount=commission, currency="TON"),
            ])

        return Response({"status": "filled"}, status=status.HTTP_200_OK)

class OrderCancel(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def post(self, request, pk):
        with transaction.atomic():
            # Получаем и блокируем ордер и пользователя
            user = User.objects.select_for_update().get(pk=request.user.pk)
            order = get_object_or_404(Order.objects.select_for_update(), pk=pk, seller=user, status="open")
            
            user.balance_cf += order.amount_cf
            user.save(update_fields=["balance_cf"])

            OrderCancelLog.objects.create(order=order)
            order.status = "cancelled"
            order.save(update_fields=["status"])

            Transaction.objects.create(
                user=user, type="refund", amount=order.amount_cf, currency="CF"
            )
        return Response({"status": "cancelled"}, status=status.HTTP_200_OK)

class TransactionList(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def get(self, request):
        qs        = request.user.transactions.all()
        paginator = LimitOffsetPagination()
        page      = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(TransactionSerializer(page, many=True).data)
    

class TreeAutoWater(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def post(self, request, pk):
        try:
            hours = int(request.data.get("hours", 24))
            if hours not in [24, 48, 72]:
                return Response({"detail": "Неверное значение hours. Допустимые значения: 24, 48, 72"}, 
                                status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({"detail": "Параметр hours должен быть целым числом"}, 
                            status=status.HTTP_400_BAD_REQUEST)
            
        tree = get_object_or_404(Tree, pk=pk, owner=request.user)
        try:
            cost = auto_water_tree(tree, request.user, hours)
            return Response({"status": "enabled", "hours": hours, "spent_cf": cost})
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class TreeFertilize(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles
    def post(self, request, pk):
        tree = get_object_or_404(Tree, pk=pk, owner=request.user)
        try:
            cost = fertilize_tree(tree, request.user)
            return Response({"status": "fertilized", "spent_cf": cost})
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class TreeUpgrade(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles
    def post(self, request, pk):
        tree = get_object_or_404(Tree, pk=pk, owner=request.user)
        result = upgrade_tree(tree, request.user)
        return Response(result)

class StakingView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles
    def get(self, request):
        stake = request.user.staking.filter(completed=False).first()
        if not stake:
            return Response({"detail": "Активный стейкинг отсутствует"}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "started_at": stake.started_at,
            "finishes_at": stake.finishes_at,
            "bonus_percent": stake.bonus_percent,
        })
    def post(self, request):
        try:
            amount = Decimal(request.data.get("amount_cf", 0))
            if amount <= 0:
                return Response({"detail": "Сумма должна быть положительной"}, 
                               status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError, InvalidOperation):
            return Response({"detail": "Неверный формат суммы"}, 
                           status=status.HTTP_400_BAD_REQUEST)
            
        try:
            days = int(request.data.get("days", 7))
            if days <= 0:
                return Response({"detail": "Количество дней должно быть положительным"}, 
                               status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({"detail": "Неверный формат количества дней"}, 
                           status=status.HTTP_400_BAD_REQUEST)
            
        try:
            stake = create_staking(request.user, amount, days)
            return Response({"status": "started", "finishes_at": stake.finishes_at}, status=status.HTTP_201_CREATED)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class SpecialTreeBuy(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes   = common_throttles

    def post(self, request, kind):
        try:
            special = buy_special_tree(request.user, kind.upper())
            return Response(
                SpecialTreeSerializer(special).data, status=status.HTTP_201_CREATED
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class AdminAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsAdminUser]
    throttle_classes = common_throttles

    def get(self, request):
        # Статистика по активности пользователей
        user_stats = {
            'total_users': User.objects.count(),
            'active_users': User.objects.filter(
                transactions__timestamp__gte=timezone.now() - timezone.timedelta(days=7)
            ).distinct().count(),
            'users_with_tg': User.objects.filter(tg_id__isnull=False).count(),
            'total_trees': Tree.objects.count(),
            'avg_tree_level': Tree.objects.aggregate(avg_level=Avg('level'))['avg_level'] or 0,
        }
        
        # Экономическая статистика
        economy_stats = {
            'total_cf_balance': User.objects.aggregate(total=Sum('balance_cf'))['total'] or 0,
            'total_ton_balance': User.objects.aggregate(total=Sum('balance_ton'))['total'] or 0,
            'total_not_balance': User.objects.aggregate(total=Sum('balance_not'))['total'] or 0,
            'orders_open': Order.objects.filter(status='open').count(),
            'orders_filled': Order.objects.filter(status='filled').count(),
            'avg_order_price': Order.objects.filter(status='filled').aggregate(
                avg_price=Avg('price_ton'))['avg_price'] or 0,
            'total_commission': Transaction.objects.filter(
                type='commission').aggregate(total=Sum('amount'))['total'] or 0,
        }
        
        # Статистика по специальным деревьям
        ton_trees_count = SpecialTree.objects.filter(kind=SpecialTree.TON).count()
        not_trees_count = SpecialTree.objects.filter(kind=SpecialTree.NOT).count()
        ton_weekly_income = get_weekly_ad_income(SpecialTree.TON)
        not_weekly_income = get_weekly_ad_income(SpecialTree.NOT)
        
        special_tree_stats = {
            'ton_trees': ton_trees_count,
            'not_trees': not_trees_count,
            'ton_weekly_total_income': ton_weekly_income,
            'not_weekly_total_income': not_weekly_income,
            'ton_profit_per_tree': ton_weekly_income / ton_trees_count if ton_trees_count > 0 else 0,
            'not_profit_per_tree': not_weekly_income / not_trees_count if not_trees_count > 0 else 0,
        }
        
        # Транзакции за последние 7 дней
        today = timezone.now().date()
        last_week = today - timezone.timedelta(days=7)
        
        transactions_by_day = Transaction.objects.filter(
            timestamp__gte=last_week
        ).annotate(
            date=TruncDate('timestamp')
        ).values('date').annotate(
            count=Count('id'),
            total_cf=Sum(
                Case(
                    When(currency='CF', then=F('amount')),
                    default=0,
                    output_field=DecimalField()
                )
            ),
            total_ton=Sum(
                Case(
                    When(currency='TON', then=F('amount')),
                    default=0,
                    output_field=DecimalField()
                )
            )
        ).order_by('date')
        
        return Response({
            'user_stats': user_stats,
            'economy_stats': economy_stats,
            'special_tree_stats': special_tree_stats,
            'transactions_by_day': list(transactions_by_day),
            'timestamp': timezone.now(),
        })

# Регистрация нового пользователя
class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = common_throttles

    def post(self, request):
        data = request.data
        username = data.get('username')
        email = data.get('email')
        password = data.get('password')
        
        if not username or not email or not password:
            return Response(
                {"detail": "Все поля username, email, password обязательны"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Проверка, что пользователь с таким именем или email не существует
        if User.objects.filter(username=username).exists():
            return Response(
                {"username": "Пользователь с таким именем уже существует"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if User.objects.filter(email=email).exists():
            return Response(
                {"email": "Пользователь с таким email уже существует"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Валидация пароля
        try:
            validate_password(password)
        except ValidationError as e:
            return Response(
                {"password": e.messages}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Создание пользователя
        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password
            )
            
            # Генерация токенов
            refresh = RefreshToken.for_user(user)
            
            return Response({
                "detail": "Пользователь успешно зарегистрирован",
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user_id": user.id,
                "username": user.username,
                "email": user.email
            }, status=status.HTTP_201_CREATED)
            
        except Exception as e:
            return Response(
                {"detail": str(e)}, 
                status=status.HTTP_400_BAD_REQUEST
            )

class ProfileAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """
        GET /api/profile/
        """
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data)

class TelegramAuthView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = common_throttles

    logger = logging.getLogger('telegram_auth')

    def verify_telegram_data(self, auth_data):
        self.logger.info("Начинаем проверку данных Telegram")

        try:
            # Debug-mode: разрешаем без хеша
            if isinstance(auth_data, str):
                parsed_data = {}
                data_pairs = auth_data.split('&')
                for pair in data_pairs:
                    if '=' not in pair:
                        continue
                    key, value = pair.split('=', 1)
                    key = urllib.parse.unquote(key)
                    value = urllib.parse.unquote(value)
                    parsed_data[key] = value
                auth_data = parsed_data

            if 'hash' not in auth_data:
                if auth_data.get('debug_mode') and 'id' in auth_data:
                    self.logger.warning("Отладочный режим: hash отсутствует, но продолжаем")
                    return auth_data
                self.logger.error("В данных отсутствует hash")
                return None

            received_hash = auth_data['hash']
            data_check_arr = [f"{k}={v}" for k, v in auth_data.items() if k != 'hash']
            data_check_arr.sort()
            data_check_string = '\n'.join(data_check_arr)

            bot_token = settings.TG_BOT_TOKEN
            secret_key = hmac.new("WebAppData".encode(), bot_token.encode(), hashlib.sha256).digest()
            calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

            if calculated_hash != received_hash:
                self.logger.error("Хеши не совпадают")
                return None

            if 'id' in auth_data:
                try:
                    auth_data['id'] = int(auth_data['id'])
                except (ValueError, TypeError):
                    self.logger.error(f"Некорректный ID: {auth_data['id']}")
                    return None

            self.logger.info("Данные Telegram успешно верифицированы")
            return auth_data

        except Exception as e:
            self.logger.exception(f"Ошибка при проверке данных Telegram: {str(e)}")
            return None

    def post(self, request):
        self.logger.info("Получен запрос на Telegram-авторизацию")

        debug_mode = request.data.get("debug_mode", False)
        direct_user_id = request.data.get("user_id")

        if debug_mode and direct_user_id:
            self.logger.warning("Работаем в отладочном режиме")
            try:
                user_id = int(direct_user_id)
            except (ValueError, TypeError):
                return Response({"detail": "Некорректный ID пользователя"}, status=400)

            auth_data = {
                "id": user_id,
                "username": f"tg_user_{user_id}",
                "first_name": "Debug",
                "last_name": "User",
                "debug_mode": True
            }
        else:
            init_data = request.data.get("telegram_init_data")
            if not init_data:
                return Response({"detail": "Отсутствуют данные инициализации Telegram"}, status=400)

            auth_data = self.verify_telegram_data(init_data)
            if not auth_data:
                return Response({"detail": "Ошибка верификации данных Telegram"}, status=400)

        user_id = auth_data.get("id")
        if not user_id:
            return Response({"detail": "ID пользователя отсутствует"}, status=400)

        try:
            user = User.objects.filter(tg_id=user_id).first()
            if not user:
                username = auth_data.get("username") or f"tg_user_{user_id}"
                first_name = auth_data.get("first_name", "")
                last_name = auth_data.get("last_name", "")
                base_username = username
                counter = 1
                while User.objects.filter(username=username).exists():
                    username = f"{base_username}_{counter}"
                    counter += 1

                user = User.objects.create(
                    username=username,
                    first_name=first_name,
                    last_name=last_name,
                    tg_id=user_id,
                    balance_cf=10.0
                )

                Transaction.objects.create(
                    user=user,
                    type="welcome_bonus",
                    amount=10.0,
                    currency="CF"
                )
                Tree.objects.create(owner=user, level=1)

            if not Tree.objects.filter(owner=user).exists():
                Tree.objects.create(owner=user, level=1)
                Transaction.objects.create(
                    user=user,
                    type="first_tree",
                    amount=0,
                    currency="CF"
                )

            refresh = RefreshToken.for_user(user)
            return Response({
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user_id": user.id,
                "username": user.username
            })

        except Exception as e:
            self.logger.exception(f"Ошибка при создании или получении пользователя: {str(e)}")
            return Response(
                {"detail": f"Ошибка обработки пользователя: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

class DonationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = DonationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        amount = serializer.validated_data['amount_cf']
        if request.user.balance_cf < amount:
            return Response({'detail': 'Недостаточно CF'}, status=status.HTTP_400_BAD_REQUEST)
        request.user.balance_cf -= amount
        request.user.save(update_fields=['balance_cf'])
        donation = serializer.save(user=request.user)
        from .models import Transaction
        Transaction.objects.create(user=request.user, type='donation', amount=amount, currency='CF')
        return Response(DonationSerializer(donation).data, status=status.HTTP_201_CREATED)

class AdSlotList(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        slots = AdSlot.objects.all()
        return Response(AdSlotSerializer(slots, many=True).data)

class AdPurchaseView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = AdPurchaseSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        slot = serializer.validated_data['slot']
        if request.user.balance_cf < slot.price_cf:
            return Response({'detail': 'Недостаточно CF'}, status=status.HTTP_400_BAD_REQUEST)
        request.user.balance_cf -= slot.price_cf
        request.user.save(update_fields=['balance_cf'])
        expires = timezone.now() + timedelta(hours=slot.duration_h)
        purchase = AdPurchase.objects.create(
            user=request.user, slot=slot, expires_at=expires
        )
        from .models import Transaction
        Transaction.objects.create(user=request.user, type='ad_purchase', amount=slot.price_cf, currency='CF')
        return Response(AdPurchaseSerializer(purchase).data, status=status.HTTP_201_CREATED)
        
