
import os
import sys
import django
import dotenv

# Загрузка переменных окружения из .env файла, если он существует
dotenv_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
if os.path.exists(dotenv_path):
    dotenv.load_dotenv(dotenv_path)

# Настройка окружения Django для запуска бота из отдельного скрипта
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crypto_backend.settings')
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
django.setup()

# Импортируем функцию запуска бота
from farm.bot import run_bot

if __name__ == "__main__":
    print("Запуск Telegram-бота Crypto Farm...")
    
    # Получаем URL веб-приложения из переменной окружения
    webapp_url = os.getenv('WEBAPP_URL')
    if not webapp_url:
        print("ВНИМАНИЕ: Переменная WEBAPP_URL не задана. Используем локальный URL для разработки.")
        webapp_url = 'https://8d4c-84-54-82-236.ngrok-free.app'
    
    print(f"WebApp URL: {webapp_url}")
    run_bot(webapp_url) 