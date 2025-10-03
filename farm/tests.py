from django.test import TestCase
from rest_framework.test import APITestCase, APIClient
from django.contrib.auth import get_user_model
from django.utils import timezone
from decimal import Decimal
from django.urls import reverse
from .models import Tree, Order, SpecialTree
from rest_framework import status
from unittest.mock import patch, Mock
import json
from .services import water_tree
from django.conf import settings
import logging

User = get_user_model()

class TreeTestCase(TestCase):
    def setUp(self):
        # Создаем тестового пользователя
        self.user = User.objects.create_user(
            username="testuser",
            password="12345",
            balance_cf=Decimal("100"),
            balance_ton=Decimal("10"),
            balance_not=Decimal("1000")
        )
        # Создаем тестовое дерево
        self.tree = Tree.objects.create(
            owner=self.user,
            level=1
        )

    def test_water_tree(self):
        """Тестирование функции полива дерева"""
        # Фиксируем начальный баланс
        initial_balance = self.user.balance_cf
        
        # Вызываем функцию полива
        with patch('farm.utils.notify.notify'):  # Мокаем уведомления
            gained = water_tree(self.tree, self.user)
        
        # Перезагружаем объект из БД
        self.user.refresh_from_db()
        self.tree.refresh_from_db()
        
        # Проверяем увеличение баланса
        self.assertEqual(self.user.balance_cf, initial_balance + gained)
        # Проверяем, что дерево было полито (имеет последнюю дату полива)
        self.assertIsNotNone(self.tree.last_watered)
        # Базовая прибыль от дерева 1-го уровня должна быть 1 CF
        self.assertEqual(gained, Decimal("1"))

    def test_fertilize_effect(self):
        """Тестирование эффекта удобрения на доход от полива"""
        # Добавляем удобрение на дерево
        self.tree.fertilizer_expires = timezone.now() + timezone.timedelta(hours=12)
        self.tree.save()
        
        # Фиксируем начальный баланс
        initial_balance = self.user.balance_cf
        
        # Вызываем функцию полива
        with patch('farm.utils.notify.notify'):  # Мокаем уведомления
            gained = water_tree(self.tree, self.user)
        
        # Перезагружаем объект из БД
        self.user.refresh_from_db()
        
        # Проверяем увеличение баланса
        self.assertEqual(self.user.balance_cf, initial_balance + gained)
        # Из-за удобрения доход должен удвоиться до 2 CF
        self.assertEqual(gained, Decimal("2"))

class APIBasicTest(APITestCase):
    def setUp(self):
        # Создаем тестового пользователя и получаем токен
        self.user = User.objects.create_user(
            username="testuser",
            password="12345",
            balance_cf=Decimal("100"),
            balance_ton=Decimal("10"),
            balance_not=Decimal("1000")
        )
        # Создаем тестовое дерево
        self.tree = Tree.objects.create(
            owner=self.user,
            level=1
        )
        
        # Настройка аутентификации
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

class TreeAPITestCase(APIBasicTest):
    def test_tree_water(self):
        """Тестирование API полива дерева"""
        url = reverse('tree-water', args=[self.tree.id])
        
        # Перехватываем уведомления
        with patch('farm.utils.notify.notify'):
            response = self.client.post(url)
        
        # Проверяем успешный ответ
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('gained_cf', response.data)
        self.assertEqual(response.data['status'], 'watered')
        
        # Проверяем, что баланс пользователя увеличился
        self.user.refresh_from_db()
        self.assertGreater(self.user.balance_cf, Decimal("100"))

    def test_tree_auto_water(self):
        """Тестирование API автоматического полива дерева"""
        url = reverse('tree-auto-water', args=[self.tree.id])
        data = {'hours': 24}
        
        # Фиксируем начальный баланс
        initial_balance = self.user.balance_cf
        
        response = self.client.post(url, data)
        
        # Проверяем успешный ответ
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('spent_cf', response.data)
        
        # Проверяем, что баланс пользователя уменьшился
        self.user.refresh_from_db()
        self.tree.refresh_from_db()
        self.assertLess(self.user.balance_cf, initial_balance)
        
        # Проверяем, что автополив включен
        self.assertIsNotNone(self.tree.auto_water_expires)

class SpecialTreeAPITestCase(APIBasicTest):
    def test_buy_ton_tree(self):
        """Тестирование API покупки специального TON-дерева"""
        url = reverse('special-tree-buy', args=['TON'])
        
        # Фиксируем начальный баланс
        initial_balance = self.user.balance_ton
        
        response = self.client.post(url)
        
        # Проверяем успешный ответ
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        
        # Проверяем, что баланс TON уменьшился
        self.user.refresh_from_db()
        self.assertLess(self.user.balance_ton, initial_balance)
        
        # Проверяем, что дерево создано
        self.assertTrue(SpecialTree.objects.filter(owner=self.user, kind='TON').exists())

class OrderAPITestCase(APIBasicTest):
    @patch('farm.serializers.settings')
    def test_create_order(self, mock_settings):
        """Тестирование API создания ордера"""
        # Настраиваем мок для settings.CURRENT_CF_PRICE
        mock_settings.CURRENT_CF_PRICE = Decimal("0.01")
        
        url = reverse('order-list')
        data = {
            'amount_cf': 10,
            'price_ton': "0.005",  # Строковый формат для JSON
            'order_type': 'sell',
            'seller': self.user.id  # Добавляем идентификатор продавца
        }
        
        # Фиксируем начальный баланс
        initial_balance = self.user.balance_cf
        
        # Выполняем запрос и получаем ответ
        response = self.client.post(url, data, format='json')
        
        # Выводим детали ответа для отладки
        if response.status_code != status.HTTP_201_CREATED:
            print(f"Error response: {response.status_code}")
            print(f"Error details: {response.data}")
        
        # Проверяем успешный ответ
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        
        # Проверяем, что баланс уменьшился
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance_cf, initial_balance - Decimal("10"))
        
        # Проверяем, что ордер создан
        self.assertTrue(Order.objects.filter(seller=self.user, amount_cf=10).exists())

    def test_fill_order(self):
        """Тестирование API исполнения ордера"""
        # Создаем второго пользователя
        buyer = User.objects.create_user(
            username="buyer",
            password="12345",
            balance_cf=Decimal("100"),
            balance_ton=Decimal("10")
        )
        
        # Создаем ордер на продажу
        order = Order.objects.create(
            seller=self.user,
            amount_cf=10,
            price_ton=Decimal("0.005"),
            order_type="sell",
            status="open",
            expires_at=timezone.now() + timezone.timedelta(days=1)
        )
        self.user.balance_cf -= 10
        self.user.save()
        
        # Аутентифицируем покупателя
        self.client.force_authenticate(user=buyer)
        
        # Выполняем ордер
        url = reverse('order-detail', args=[order.id])
        
        # Перехватываем уведомления и вызов комиссионной задачи
        with patch('farm.utils.notify.notify'), patch('farm.tasks.log_commission_transfer.delay'):
            response = self.client.post(url)
        
        # Проверяем успешный ответ
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Проверяем баланс покупателя (должен получить 10 CF)
        buyer.refresh_from_db()
        self.assertEqual(buyer.balance_cf, Decimal("110"))
        
        # Проверяем баланс продавца (должен получить TON за вычетом комиссии)
        self.user.refresh_from_db()
        expected_ton = Decimal("10") + (Decimal("0.005") * Decimal("10") * Decimal("0.97"))
        self.assertAlmostEqual(self.user.balance_ton, expected_ton, delta=Decimal("0.00000001"))
        
        # Проверяем статус ордера
        order.refresh_from_db()
        self.assertEqual(order.status, "filled")

class JWTAuthTestCase(APITestCase):
    """Тесты для JWT авторизации"""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser', 
            password='testpassword',
            tg_id=12345
        )
        
    def test_jwt_auth(self):
        """Проверка получения JWT токена и доступа к защищенным ресурсам"""
        # 1. Получаем токен
        response = self.client.post('/api/token/', {
            'username': 'testuser',
            'password': 'testpassword'
        }, format='json')
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        
        token = response.data['access']
        
        # 2. Используем токен для доступа к защищенному ресурсу (список деревьев)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = self.client.get('/api/trees/', format='json')
        
        self.assertEqual(response.status_code, 200)
        
        # 3. Проверяем доступ без токена (должен быть запрещен)
        self.client.credentials()  # Удаляем авторизацию
        response = self.client.get('/api/trees/', format='json')
        
        self.assertEqual(response.status_code, 401)
