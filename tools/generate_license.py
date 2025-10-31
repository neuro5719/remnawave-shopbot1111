#!/usr/bin/env python3
"""
Утилита для генерации лицензионных ключей через командную строку
"""
import sys
import os
from pathlib import Path

# Добавляем путь к модулям проекта
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from shop_bot.data_manager.license_manager import LicenseManager
from shop_bot.data_manager.database import DB_FILE


def main():
    print("=" * 60)
    print("🔐 Генератор лицензионных ключей Remnawave ShopBot")
    print("=" * 60)
    print()
    
    # Инициализация менеджера лицензий
    license_manager = LicenseManager(DB_FILE)
    
    # Запрос данных
    print("Введите данные для новой лицензии:")
    print()
    
    customer_name = input("Имя клиента (опционально): ").strip() or None
    customer_email = input("Email клиента (опционально): ").strip() or None
    
    print()
    print("Тип лицензии:")
    print("  1. Standard (стандартная)")
    print("  2. Premium (премиум)")
    print("  3. Enterprise (корпоративная)")
    license_type_choice = input("Выберите тип (1-3) [1]: ").strip() or "1"
    
    license_types = {
        "1": "standard",
        "2": "premium",
        "3": "enterprise"
    }
    license_type = license_types.get(license_type_choice, "standard")
    
    max_activations = input("Максимум активаций [1]: ").strip() or "1"
    try:
        max_activations = int(max_activations)
    except ValueError:
        print("⚠️  Неверное значение, используется 1")
        max_activations = 1
    
    expires_days = input("Срок действия в днях (оставьте пустым для бессрочной): ").strip()
    if expires_days:
        try:
            expires_days = int(expires_days)
        except ValueError:
            print("⚠️  Неверное значение, лицензия будет бессрочной")
            expires_days = None
    else:
        expires_days = None
    
    notes = input("Примечания (опционально): ").strip() or None
    
    print()
    print("Генерация лицензии...")
    
    # Генерируем лицензию
    success, message, license_key = license_manager.generate_license(
        customer_name=customer_name,
        customer_email=customer_email,
        max_activations=max_activations,
        expires_days=expires_days,
        license_type=license_type,
        notes=notes
    )
    
    print()
    if success:
        print("✅ Лицензия успешно создана!")
        print()
        print("=" * 60)
        print(f"📋 Лицензионный ключ:")
        print()
        print(f"  {license_key}")
        print()
        print("=" * 60)
        print()
        print("Детали лицензии:")
        print(f"  • Клиент: {customer_name or 'Не указан'}")
        if customer_email:
            print(f"  • Email: {customer_email}")
        print(f"  • Тип: {license_type.upper()}")
        print(f"  • Макс. активаций: {max_activations}")
        print(f"  • Срок действия: {'Бессрочно' if not expires_days else f'{expires_days} дней'}")
        if notes:
            print(f"  • Примечания: {notes}")
        print()
        print("📧 Отправьте этот ключ клиенту для установки.")
    else:
        print(f"❌ Ошибка: {message}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Генерация отменена")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Критическая ошибка: {e}")
        sys.exit(1)

