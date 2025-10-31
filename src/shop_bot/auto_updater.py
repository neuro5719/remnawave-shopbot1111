"""
Система автоматического обновления с проверкой лицензии
"""
import os
import logging
import asyncio
import aiohttp
import subprocess
import hashlib
import tarfile
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Dict, Tuple
from datetime import datetime

logger = logging.getLogger(__name__)


class AutoUpdater:
    """Автоматическое обновление с поддержкой лицензий"""
    
    def __init__(
        self,
        license_server: str = "https://your-license-server.com",
        project_root: Optional[Path] = None
    ):
        self.license_server = license_server
        self.api_url = f"{license_server}/api/v1"
        
        if project_root is None:
            # Определяем корневую директорию проекта
            self.project_root = Path(__file__).parent.parent.parent
        else:
            self.project_root = Path(project_root)
        
        self.license_dir = self.project_root / '.license'
        self.license_key_file = self.license_dir / 'license_key'
        self.fingerprint_file = self.license_dir / 'server_fingerprint'
        
        # Альтернативное расположение для обратной совместимости
        self.home_license_dir = Path.home() / '.remnawave-shopbot'
        self.home_license_key = self.home_license_dir / 'license_key'
        self.home_fingerprint = self.home_license_dir / 'server_fingerprint'
    
    def _load_license_key(self) -> Optional[str]:
        """Загрузить лицензионный ключ"""
        # Сначала проверяем локальную директорию проекта
        if self.license_key_file.exists():
            try:
                return self.license_key_file.read_text().strip()
            except Exception as e:
                logger.error(f"Ошибка чтения локального ключа лицензии: {e}")
        
        # Затем проверяем домашнюю директорию
        if self.home_license_key.exists():
            try:
                return self.home_license_key.read_text().strip()
            except Exception as e:
                logger.error(f"Ошибка чтения ключа лицензии из home: {e}")
        
        # Проверяем переменную окружения
        env_key = os.getenv('REMNAWAVE_LICENSE_KEY')
        if env_key:
            return env_key.strip()
        
        logger.warning("Лицензионный ключ не найден")
        return None
    
    def _load_server_fingerprint(self) -> Optional[str]:
        """Загрузить отпечаток сервера"""
        # Сначала проверяем локальную директорию проекта
        if self.fingerprint_file.exists():
            try:
                return self.fingerprint_file.read_text().strip()
            except Exception as e:
                logger.error(f"Ошибка чтения локального fingerprint: {e}")
        
        # Затем проверяем домашнюю директорию
        if self.home_fingerprint.exists():
            try:
                return self.home_fingerprint.read_text().strip()
            except Exception as e:
                logger.error(f"Ошибка чтения fingerprint из home: {e}")
        
        # Генерируем новый отпечаток
        return self._generate_server_fingerprint()
    
    def _generate_server_fingerprint(self) -> str:
        """Генерация уникального отпечатка сервера"""
        try:
            import platform
            import uuid
            
            info_parts = [
                platform.node(),
                platform.machine(),
                platform.processor(),
            ]
            
            try:
                mac = ':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff) 
                               for elements in range(0, 2*6, 2)][::-1])
                info_parts.append(mac)
            except:
                pass
            
            fingerprint_data = '|'.join(filter(None, info_parts))
            return hashlib.sha256(fingerprint_data.encode()).hexdigest()
        except Exception as e:
            logger.error(f"Ошибка генерации fingerprint: {e}")
            return hashlib.sha256(str(os.urandom(32)).encode()).hexdigest()
    
    def _save_license_info(self, license_key: str, fingerprint: str):
        """Сохранить информацию о лицензии"""
        try:
            # Сохраняем в локальную директорию проекта
            self.license_dir.mkdir(parents=True, exist_ok=True)
            self.license_key_file.write_text(license_key)
            self.fingerprint_file.write_text(fingerprint)
            
            # Устанавливаем права доступа
            os.chmod(self.license_key_file, 0o600)
            os.chmod(self.fingerprint_file, 0o600)
            
            logger.info("Информация о лицензии сохранена")
        except Exception as e:
            logger.error(f"Ошибка сохранения информации о лицензии: {e}")
    
    def _get_current_version(self) -> str:
        """Получить текущую версию"""
        try:
            version_file = self.project_root / 'VERSION'
            if version_file.exists():
                return version_file.read_text().strip()
            
            # Пробуем получить из pyproject.toml
            pyproject_file = self.project_root / 'pyproject.toml'
            if pyproject_file.exists():
                import re
                content = pyproject_file.read_text()
                match = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
                if match:
                    return match.group(1)
        except Exception as e:
            logger.error(f"Ошибка получения текущей версии: {e}")
        
        return "1.2.5"
    
    async def check_for_updates(self) -> Tuple[bool, Optional[Dict]]:
        """
        Проверка наличия обновлений
        
        Returns:
            (has_update, update_info)
        """
        license_key = self._load_license_key()
        if not license_key:
            logger.error("Лицензионный ключ не найден")
            return False, None
        
        fingerprint = self._load_server_fingerprint()
        current_version = self._get_current_version()
        
        try:
            async with aiohttp.ClientSession() as session:
                payload = {
                    'license_key': license_key,
                    'server_fingerprint': fingerprint,
                    'current_version': current_version
                }
                
                async with session.post(
                    f"{self.api_url}/license/check-update",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        if data.get('update_available'):
                            logger.info(f"Доступно обновление: {data.get('latest_version')}")
                            return True, data
                        else:
                            logger.info("Обновления не требуются")
                            return False, data
                    
                    elif response.status == 403:
                        error_data = await response.json()
                        logger.error(f"Ошибка лицензии: {error_data.get('error', 'Unknown')}")
                        return False, None
                    
                    else:
                        logger.error(f"Ошибка проверки обновлений: HTTP {response.status}")
                        return False, None
                        
        except asyncio.TimeoutError:
            logger.error("Таймаут при проверке обновлений")
            return False, None
        except Exception as e:
            logger.error(f"Ошибка при проверке обновлений: {e}")
            return False, None
    
    async def download_update(self, version: str) -> Tuple[bool, Optional[Path]]:
        """
        Скачать файл обновления
        
        Returns:
            (success, file_path)
        """
        license_key = self._load_license_key()
        if not license_key:
            logger.error("Лицензионный ключ не найден")
            return False, None
        
        fingerprint = self._load_server_fingerprint()
        
        try:
            async with aiohttp.ClientSession() as session:
                # Отправляем POST запрос с лицензионным ключом
                payload = {
                    'license_key': license_key,
                    'server_fingerprint': fingerprint
                }
                
                url = f"{self.api_url}/license/download/{version}"
                
                async with session.post(
                    url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=300)
                ) as response:
                    if response.status == 200:
                        # Создаем временный файл для скачивания
                        temp_file = Path(tempfile.mktemp(suffix='.tar.gz'))
                        
                        with open(temp_file, 'wb') as f:
                            while True:
                                chunk = await response.content.read(8192)
                                if not chunk:
                                    break
                                f.write(chunk)
                        
                        logger.info(f"Обновление {version} скачано: {temp_file}")
                        return True, temp_file
                    
                    elif response.status == 403:
                        error_data = await response.json()
                        logger.error(f"Ошибка доступа: {error_data.get('error', 'Unknown')}")
                        return False, None
                    
                    else:
                        logger.error(f"Ошибка скачивания: HTTP {response.status}")
                        return False, None
                        
        except Exception as e:
            logger.error(f"Ошибка при скачивании обновления: {e}")
            return False, None
    
    def apply_update(self, archive_path: Path) -> Tuple[bool, str]:
        """
        Применить обновление из архива
        
        Args:
            archive_path: Путь к архиву с обновлением
        
        Returns:
            (success, message)
        """
        try:
            # Создаем резервную копию текущей версии
            backup_dir = self.project_root.parent / f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            logger.info(f"Создание резервной копии в {backup_dir}")
            
            shutil.copytree(
                self.project_root,
                backup_dir,
                ignore=shutil.ignore_patterns('*.pyc', '__pycache__', '.git', 'venv', 'users.db')
            )
            
            # Извлекаем архив
            logger.info(f"Извлечение архива {archive_path}")
            
            with tarfile.open(archive_path, 'r:gz') as tar:
                # Создаем временную директорию для распаковки
                temp_extract_dir = Path(tempfile.mkdtemp())
                tar.extractall(temp_extract_dir)
                
                # Находим корневую директорию в архиве
                extracted_items = list(temp_extract_dir.iterdir())
                if len(extracted_items) == 1 and extracted_items[0].is_dir():
                    source_dir = extracted_items[0]
                else:
                    source_dir = temp_extract_dir
                
                # Копируем файлы, кроме некоторых
                ignore_patterns = shutil.ignore_patterns(
                    '*.pyc', '__pycache__', '.git', 'venv', 
                    'users.db', '.env', '.license'
                )
                
                for item in source_dir.iterdir():
                    dest_item = self.project_root / item.name
                    
                    # Пропускаем защищенные файлы
                    if item.name in ['users.db', '.env', '.license']:
                        continue
                    
                    if item.is_dir():
                        if dest_item.exists():
                            shutil.rmtree(dest_item)
                        shutil.copytree(item, dest_item, ignore=ignore_patterns)
                    else:
                        shutil.copy2(item, dest_item)
                
                # Удаляем временную директорию
                shutil.rmtree(temp_extract_dir)
            
            # Удаляем скачанный архив
            archive_path.unlink()
            
            logger.info("Обновление успешно применено")
            
            return True, f"Обновление применено. Резервная копия: {backup_dir}"
            
        except Exception as e:
            logger.error(f"Ошибка при применении обновления: {e}")
            return False, f"Ошибка: {str(e)}"
    
    def restart_services(self) -> Tuple[bool, str]:
        """Перезапуск сервисов"""
        try:
            logger.info("Перезапуск Docker контейнеров...")
            
            # Проверяем наличие docker-compose
            result = subprocess.run(
                ["docker-compose", "--version"],
                capture_output=True,
                cwd=self.project_root
            )
            
            if result.returncode != 0:
                return False, "docker-compose не найден"
            
            # Перезапускаем контейнеры
            result = subprocess.run(
                ["docker-compose", "restart"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=60
            )
            
            if result.returncode == 0:
                return True, "Сервисы успешно перезапущены"
            else:
                return False, f"Ошибка перезапуска: {result.stderr}"
                
        except subprocess.TimeoutExpired:
            return False, "Таймаут при перезапуске сервисов"
        except Exception as e:
            logger.error(f"Ошибка перезапуска сервисов: {e}")
            return False, f"Ошибка: {str(e)}"
    
    async def auto_update(self) -> Tuple[bool, str]:
        """
        Автоматическое обновление (проверка -> скачивание -> применение)
        
        Returns:
            (success, message)
        """
        logger.info("Запуск автоматического обновления...")
        
        # Проверяем обновления
        has_update, update_info = await self.check_for_updates()
        
        if not has_update:
            if update_info:
                return True, "Система обновлена до последней версии"
            else:
                return False, "Ошибка проверки обновлений"
        
        version = update_info.get('latest_version')
        logger.info(f"Начинаю обновление до версии {version}")
        
        # Скачиваем обновление
        success, archive_path = await self.download_update(version)
        if not success or not archive_path:
            return False, "Ошибка скачивания обновления"
        
        # Применяем обновление
        success, message = self.apply_update(archive_path)
        if not success:
            return False, f"Ошибка применения обновления: {message}"
        
        # Перезапускаем сервисы
        success, restart_msg = self.restart_services()
        if not success:
            logger.warning(f"Ошибка перезапуска: {restart_msg}")
            return True, f"Обновление применено, но требуется ручной перезапуск. {message}"
        
        return True, f"Система успешно обновлена до версии {version}. {restart_msg}"


# Глобальный экземпляр
auto_updater = AutoUpdater()

