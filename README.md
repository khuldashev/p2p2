# Crypto Farm - P2P Telegram Mini App

Криптовалютная игра в формате Telegram Mini App, где пользователи выращивают виртуальные деревья, собирают криптовалюту и торгуют ей с другими игроками.

## Обзор проекта

Проект состоит из трех основных частей:
1. **Django-бэкенд** - REST API для игровой логики
2. **Telegram Bot** - интерфейс для взаимодействия с пользователем через Telegram
3. **Telegram Mini App фронтенд** - веб-интерфейс, встраиваемый в Telegram

## Требования

- Python 3.8+
- Django 5.2+
- Telegram Bot API ключ
- HTTPS-домен для размещения Mini App

## Установка и запуск

### 1. Клонирование репозитория и установка зависимостей

```bash
git clone https://github.com/your-username/crypto-farm.git
cd crypto-farm
python -m venv venv
source venv/bin/activate  # На Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Настройка переменных окружения

Создайте файл `.env` в корне проекта, используя `.env.example` как шаблон:

```
# Django settings
DEBUG=False
SECRET_KEY=your-secret-key-here

# Telegram Bot
TG_BOT_TOKEN=your_telegram_bot_token

# Webapp URL
WEBAPP_URL=https://your-domain.com

# TON кошелек
SYSTEM_TON_WALLET=your_ton_wallet_address
```

### 3. Применение миграций базы данных

```bash
python manage.py migrate
```

### 4. Создание суперпользователя для доступа к админ-панели

```bash
python manage.py createsuperuser
```

### 5. Запуск проекта для разработки

Запустите Django-сервер:
```bash
python manage.py runserver
```

В отдельном терминале запустите Telegram бот:
```bash
python run_bot.py
```

## Структура проекта

- `crypto_backend/` - основные настройки Django-проекта
- `farm/` - основное приложение с игровой логикой и API
  - `models.py` - модели данных
  - `views.py` - обработчики API-запросов
  - `bot.py` - логика Telegram бота
  - `services.py` - бизнес-логика
  - `tasks.py` - фоновые задачи Celery
- `telegram_frontend/` - HTML/JS код для Telegram Mini App

## Настройка для Production

1. Обновите `.env` файл с правильными настройками
2. Настройте HTTPS для вашего домена
3. Настройте Nginx/Apache для проксирования запросов к Django
4. Используйте Gunicorn/uWSGI для запуска Django
5. Настройте Redis/RabbitMQ для Celery

## Использование ngrok для разработки

Для локальной разработки можно использовать ngrok для получения HTTPS-URL:

```bash
ngrok http 8000
```

Затем обновите `WEBAPP_URL` в `.env` на URL от ngrok.

## Лицензия

MIT

## Контакты

Для вопросов и предложений: your-email@example.com 