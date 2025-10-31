#!/usr/bin/env bash
# Скрипт для создания пакета обновления

set -e

VERSION="${1:-}"
OUTPUT_DIR="updates"

if [[ -z "$VERSION" ]]; then
    echo "Использование: ./create_update_package.sh <версия>"
    echo "Пример: ./create_update_package.sh 1.2.6"
    exit 1
fi

echo "🔧 Создание пакета обновления для версии $VERSION..."

# Создаем директорию для обновлений если её нет
mkdir -p "$OUTPUT_DIR"

# Имя выходного файла
OUTPUT_FILE="$OUTPUT_DIR/remnawave-shopbot-$VERSION.tar.gz"

# Временная директория для подготовки файлов
TEMP_DIR=$(mktemp -d)
PROJECT_NAME="remnawave-shopbot"

echo "📦 Копирование файлов проекта..."

# Копируем файлы проекта
rsync -av \
    --exclude='.git' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='venv' \
    --exclude='env' \
    --exclude='users.db' \
    --exclude='users-*.db' \
    --exclude='.env' \
    --exclude='.license' \
    --exclude='updates' \
    --exclude='backups' \
    --exclude='*.log' \
    . "$TEMP_DIR/$PROJECT_NAME/"

# Обновляем версию в VERSION файле
echo "$VERSION" > "$TEMP_DIR/$PROJECT_NAME/VERSION"

# Обновляем версию в pyproject.toml
if [[ -f "$TEMP_DIR/$PROJECT_NAME/pyproject.toml" ]]; then
    sed -i "s/version = \".*\"/version = \"$VERSION\"/" "$TEMP_DIR/$PROJECT_NAME/pyproject.toml"
fi

echo "📝 Создание архива..."

# Создаем архив
cd "$TEMP_DIR"
tar -czf "$OUTPUT_FILE" "$PROJECT_NAME/"
cd - > /dev/null

# Очищаем временную директорию
rm -rf "$TEMP_DIR"

# Вычисляем SHA256
SHA256=$(sha256sum "$OUTPUT_FILE" | awk '{print $1}')

# Получаем размер файла
SIZE=$(du -h "$OUTPUT_FILE" | awk '{print $1}')

echo ""
echo "✅ Пакет обновления создан!"
echo ""
echo "📦 Файл: $OUTPUT_FILE"
echo "📏 Размер: $SIZE"
echo "🔐 SHA256: $SHA256"
echo ""
echo "Теперь загрузите этот файл через веб-панель:"
echo "  Настройки → Обновления → Загрузить обновление"
echo ""

