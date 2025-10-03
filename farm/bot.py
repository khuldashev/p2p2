"""
Модуль для обработки Telegram-бота и запуска Mini App
"""
import logging
import os
from telegram import Update, WebAppInfo, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from django.conf import settings

# Настройка логгирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

# Конфигурация для Mini App - настройка домена из переменных окружения
WEBAPP_URL = os.getenv('WEBAPP_URL', 'https://8d4c-84-54-82-236.ngrok-free.app')

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик команды /start"""
    user = update.effective_user
    logger.info(f"Пользователь {user.id} ({user.username}) запустил бота")
    
    # Получаем URL из контекста бота
    webapp_url = context.bot_data.get("webapp_url", WEBAPP_URL)
    
    # Приветственное сообщение
    await update.message.reply_text(
        f"Привет, {user.first_name}! 👋\n\n"
        "Добро пожаловать в Crypto Farm!\n"
        "Выращивай деревья, собирай криптовалюту и торгуй с другими игроками."
    )
    
    # Кнопка "Играть" для открытия WebApp
    webapp_button = InlineKeyboardMarkup([
        [InlineKeyboardButton("🌿 Играть", web_app=WebAppInfo(url=webapp_url))]
    ])
    
    # Отправляем сообщение с кнопкой для запуска веб-приложения
    await update.message.reply_text(
        "Нажми на кнопку ниже, чтобы начать игру:", 
        reply_markup=webapp_button
    )

async def handle_webapp_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик данных из Web App"""
    if update.effective_message.web_app_data:
        data = update.effective_message.web_app_data.data
        await update.message.reply_text(f"Получены данные из Mini App: {data}")

def setup_application(token=None, webapp_url=None):
    """Настройка и запуск бота"""
    bot_token = token or settings.TG_BOT_TOKEN
    
    if not bot_token:
        logger.error("TG_BOT_TOKEN не настроен. Бот не может быть запущен.")
        return None
    
    # Используем URL из параметра или настроек
    webapp = webapp_url or WEBAPP_URL
    
    # Создаем приложение
    application = Application.builder().token(bot_token).build()
    # Регистрируем обработчики команд
    application.add_handler(CommandHandler("start", start))
    
    # Регистрируем обработчик веб-приложений
    application.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, handle_webapp_data))
    
    # Регистрируем обработчик ошибок
    application.add_error_handler(lambda update, context: 
        logger.error(f"Update {update} caused error {context.error}"))
    
    # Сохраняем URL для использования в обработчиках
    application.bot_data["webapp_url"] = webapp
    
    return application

def run_bot(webapp_url=None):
    """Запуск бота в режиме long-polling"""
    application = setup_application(webapp_url=webapp_url)
    
    if not application:
        logger.error("Не удалось настроить приложение бота. Проверьте токен и настройки.")
        return
    
    # Выводим информацию для отладки
    logger.info(f"Запуск бота с WebApp URL: {application.bot_data.get('webapp_url')}")
    
    # Запускаем бота
    logger.info("Запуск бота в режиме long-polling")
    application.run_polling()

if __name__ == '__main__':
    run_bot() 