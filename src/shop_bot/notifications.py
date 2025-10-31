import logging
from datetime import datetime
from typing import Optional
from aiogram import Bot

from shop_bot.data_manager import remnawave_repository as rw_repo

logger = logging.getLogger(__name__)

# Глобальный экземпляр бота для уведомлений
_global_bot_instance: Bot | None = None

def set_global_bot_instance(bot: Bot | None):
    """Установить глобальный экземпляр бота для отправки уведомлений"""
    global _global_bot_instance
    _global_bot_instance = bot

async def send_critical_notification(bot: Bot | None, event_type: str, message: str, details: str = ""):
    """Отправка критических уведомлений админам"""
    # Используем переданный бот или глобальный экземпляр
    bot_instance = bot or _global_bot_instance
    if not bot_instance:
        return
    
    try:
        admin_ids = rw_repo.get_admin_ids() or set()
    except Exception:
        admin_ids = set()
    
    if not admin_ids:
        return
    
    # Определяем эмодзи и заголовок в зависимости от типа события
    event_configs = {
        'bot_start': {'emoji': '🟢', 'title': 'БОТ ЗАПУЩЕН'},
        'bot_stop': {'emoji': '🔴', 'title': 'БОТ ОСТАНОВЛЕН'},
        'bot_error': {'emoji': '🚨', 'title': 'ОШИБКА БОТА'},
        'server_offline': {'emoji': '🔴', 'title': 'СЕРВЕР ОФФЛАЙН'},
        'server_high_load': {'emoji': '⚠️', 'title': 'ВЫСОКАЯ НАГРУЗКА'},
        'database_error': {'emoji': '💾', 'title': 'ОШИБКА БАЗЫ ДАННЫХ'},
        'payment_error': {'emoji': '💳', 'title': 'ОШИБКА ПЛАТЕЖЕЙ'},
        'system_error': {'emoji': '🔧', 'title': 'СИСТЕМНАЯ ОШИБКА'}
    }
    
    config = event_configs.get(event_type, {'emoji': '⚠️', 'title': 'УВЕДОМЛЕНИЕ'})
    
    text_lines = [
        f"{config['emoji']} <b>{config['title']}</b>",
        "",
        f"📝 <b>Сообщение:</b> {message}",
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%d.%m.%Y %H:%M:%S')}</code>"
    ]
    
    if details:
        text_lines.extend([
            "",
            f"📋 <b>Детали:</b> {details}"
        ])
    
    text = "\n".join(text_lines)
    
    # Отправляем уведомление всем админам
    for admin_id in admin_ids:
        try:
            await bot_instance.send_message(admin_id, text, parse_mode='HTML')
        except Exception:
            continue
