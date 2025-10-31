import os
import json
import subprocess
import logging
import asyncio
import aiohttp
from typing import Dict, Optional, Tuple
from datetime import datetime

logger = logging.getLogger(__name__)

class VersionManager:
    def __init__(self):
        self.current_version = self._get_current_version()
        self.github_repo = "tweopi/remnawave-shopbot"
        self.github_api_url = f"https://api.github.com/repos/{self.github_repo}/releases/latest"
        
    def _get_current_version(self) -> str:
        """Получить текущую версию"""
        # Всегда используем fallback версию для стабильности
        return self._get_fallback_version()
    
    def _get_git_version(self) -> str:
        """Получить версию из git тегов"""
        try:
            # Получаем путь к корню проекта
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            
            # Проверяем, есть ли git в системе
            try:
                subprocess.run(["git", "--version"], capture_output=True, check=True)
            except (subprocess.CalledProcessError, FileNotFoundError):
                logger.debug("Git не найден в системе, используем fallback версию")
                return self._get_fallback_version()
            
            # Сначала пробуем получить последний тег
            result = subprocess.run(
                ["git", "describe", "--tags", "--abbrev=0"],
                capture_output=True,
                text=True,
                cwd=project_root
            )
            if result.returncode == 0:
                version = result.stdout.strip()
                # Убираем префикс 'v' если есть
                if version.startswith('v'):
                    version = version[1:]
                
                # Проверяем, что версия не старше fallback версии
                fallback_version = self._get_fallback_version()
                if self._compare_versions(version, fallback_version) < 0:
                    logger.info(f"Git тег {version} старше fallback версии {fallback_version}, используем fallback")
                    return fallback_version
                
                return version
            
            # Если тегов нет, используем fallback версию
            return self._get_fallback_version()
                
        except Exception as e:
            logger.warning(f"Ошибка получения версии из git: {e}")
            
        return self._get_fallback_version()
    
    def _get_fallback_version(self) -> str:
        """Получить версию из файлов как fallback"""
        try:
            # Пробуем прочитать из pyproject.toml
            pyproject_path = os.path.join(os.path.dirname(__file__), "..", "..", "pyproject.toml")
            if os.path.exists(pyproject_path):
                with open(pyproject_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    # Ищем версию в формате version = "x.x.x"
                    import re
                    match = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
                    if match:
                        version = match.group(1)
                        # Проверяем, что версия не меньше 1.3.0
                        if self._compare_versions(version, "1.3.0") >= 0:
                            return version
                        else:
                            logger.info(f"Версия в pyproject.toml ({version}) меньше 1.3.0, используем 1.3.0")
                            return "1.3.0"
            
            # Если не найдено, пробуем VERSION файл
            version_path = os.path.join(os.path.dirname(__file__), "..", "..", "VERSION")
            if os.path.exists(version_path):
                with open(version_path, 'r', encoding='utf-8') as f:
                    version = f.read().strip()
                    # Проверяем, что версия не меньше 1.3.0
                    if self._compare_versions(version, "1.3.0") >= 0:
                        return version
                    else:
                        logger.info(f"Версия в VERSION ({version}) меньше 1.3.0, используем 1.3.0")
                        return "1.3.0"
                    
        except Exception as e:
            logger.warning(f"Ошибка получения fallback версии: {e}")
            
        return "1.3.0"
    
    def _restart_container(self):
        """Перезапустить Docker контейнер"""
        try:
            logger.info("Запускаю перезапуск контейнера...")
            
            # Получаем путь к корню проекта
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            
            # Проверяем, есть ли docker-compose
            try:
                subprocess.run(["docker-compose", "--version"], capture_output=True, check=True)
            except (subprocess.CalledProcessError, FileNotFoundError):
                logger.warning("Docker-compose не найден, пропускаем перезапуск контейнера")
                return
            
            # Выполняем перезапуск контейнера
            restart_result = subprocess.run(
                ["docker-compose", "restart"],
                capture_output=True,
                text=True,
                cwd=project_root,
                timeout=60
            )
            
            if restart_result.returncode == 0:
                logger.info("Контейнер успешно перезапущен")
            else:
                logger.error(f"Ошибка при перезапуске контейнера: {restart_result.stderr}")
                
        except subprocess.TimeoutExpired:
            logger.error("Таймаут при перезапуске контейнера")
        except Exception as e:
            logger.error(f"Ошибка при перезапуске контейнера: {e}")
    
    def _compare_versions(self, version1: str, version2: str) -> int:
        """Сравнить две версии. Возвращает -1 если version1 < version2, 0 если равны, 1 если version1 > version2"""
        try:
            v1_parts = [int(x) for x in version1.split('.')]
            v2_parts = [int(x) for x in version2.split('.')]
            
            # Дополняем до одинаковой длины
            max_len = max(len(v1_parts), len(v2_parts))
            v1_parts.extend([0] * (max_len - len(v1_parts)))
            v2_parts.extend([0] * (max_len - len(v2_parts)))
            
            if v1_parts < v2_parts:
                return -1
            elif v1_parts > v2_parts:
                return 1
            else:
                return 0
        except Exception:
            return 0
    
    async def get_latest_version(self) -> Optional[Dict]:
        """Получить информацию о последней версии с GitHub"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.github_api_url) as response:
                    if response.status == 200:
                        data = await response.json()
                        latest_version = data.get('tag_name', '').lstrip('v')
                        return {
                            'latest_version': latest_version,
                            'latest_name': data.get('name', ''),
                            'latest_body': data.get('body', ''),
                            'published_at': data.get('published_at', ''),
                            'latest_url': data.get('html_url', ''),
                            'prerelease': data.get('prerelease', False)
                        }
                    else:
                        logger.error(f"GitHub API вернул статус {response.status}")
        except Exception as e:
            logger.error(f"Ошибка получения версии с GitHub: {e}")
        return None
    
    def is_update_available(self, latest_version: str) -> bool:
        """Проверить, доступно ли обновление"""
        try:
            return self._compare_versions(latest_version, self.current_version) > 0
        except Exception as e:
            logger.error(f"Ошибка сравнения версий: {e}")
            return False
    
    async def update_project(self) -> Tuple[bool, str]:
        """Обновить проект через git pull"""
        try:
            # Получаем путь к корню проекта
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            
            # Проверяем, есть ли git в системе
            try:
                subprocess.run(["git", "--version"], capture_output=True, check=True)
            except (subprocess.CalledProcessError, FileNotFoundError):
                return False, "Git не найден в системе. Обновление невозможно. Установите git или используйте Docker с git."
            
            # Проверяем, что это git репозиторий
            if not os.path.exists(os.path.join(project_root, '.git')):
                return False, "Проект не является Git репозиторием. Обновление невозможно."
            
            # Пробуем выполнить git pull напрямую
            result = subprocess.run(
                ["git", "pull", "origin", "main"],
                capture_output=True,
                text=True,
                cwd=project_root,
                timeout=60
            )
            
            if result.returncode == 0:
                # Проверяем, были ли изменения
                if "Already up to date" in result.stdout:
                    return True, "Проект уже обновлен до последней версии"
                else:
                    # Запускаем перезапуск контейнера
                    self._restart_container()
                    return True, f"Проект успешно обновлен:\n{result.stdout}\n\n🔄 Контейнер перезапускается..."
            else:
                # Анализируем ошибку и пытаемся принудительно обновить
                error_msg = result.stderr
                if "Your local changes" in error_msg or "untracked working tree files" in error_msg:
                    # Принудительно сохраняем изменения и обновляем
                    logger.info("Принудительное обновление с сохранением изменений...")
                    
                    # Сохраняем изменения в stash
                    stash_result = subprocess.run(
                        ["git", "stash", "push", "-m", "Auto-save before update"],
                        capture_output=True,
                        text=True,
                        cwd=project_root,
                        timeout=30
                    )
                    
                    # Пробуем обновить снова
                    pull_result = subprocess.run(
                        ["git", "pull", "origin", "main"],
                        capture_output=True,
                        text=True,
                        cwd=project_root,
                        timeout=60
                    )
                    
                    if pull_result.returncode == 0:
                        # Восстанавливаем изменения поверх обновления
                        pop_result = subprocess.run(
                            ["git", "stash", "pop"],
                            capture_output=True,
                            text=True,
                            cwd=project_root,
                            timeout=30
                        )
                        
                        if "Already up to date" in pull_result.stdout:
                            return True, "Проект уже обновлен до последней версии (изменения сохранены)"
                        else:
                            # Запускаем перезапуск контейнера
                            self._restart_container()
                            return True, f"Проект успешно обновлен с сохранением изменений:\n{pull_result.stdout}\n\n🔄 Контейнер перезапускается..."
                    else:
                        # Если stash не помог, пробуем принудительный reset
                        logger.info("Stash не помог, пробуем принудительный reset...")
                        
                        reset_result = subprocess.run(
                            ["git", "reset", "--hard", "HEAD"],
                            capture_output=True,
                            text=True,
                            cwd=project_root,
                            timeout=30
                        )
                        
                        clean_result = subprocess.run(
                            ["git", "clean", "-fd"],
                            capture_output=True,
                            text=True,
                            cwd=project_root,
                            timeout=30
                        )
                        
                        # Пробуем обновить после reset
                        final_pull = subprocess.run(
                            ["git", "pull", "origin", "main"],
                            capture_output=True,
                            text=True,
                            cwd=project_root,
                            timeout=60
                        )
                        
                        if final_pull.returncode == 0:
                            if "Already up to date" in final_pull.stdout:
                                return True, "Проект уже обновлен до последней версии (локальные изменения отменены)"
                            else:
                                # Запускаем перезапуск контейнера
                                self._restart_container()
                                return True, f"Проект успешно обновлен (локальные изменения отменены):\n{final_pull.stdout}\n\n🔄 Контейнер перезапускается..."
                        else:
                            return False, f"Не удалось обновить даже после принудительного reset: {final_pull.stderr}"
                else:
                    return False, f"Ошибка обновления: {error_msg}"
                
        except subprocess.TimeoutExpired:
            return False, "Таймаут при обновлении проекта"
        except Exception as e:
            logger.error(f"Критическая ошибка при обновлении проекта: {e}", exc_info=True)
            return False, f"Критическая ошибка при обновлении: {str(e)}"
    
    def get_version_info(self) -> Dict:
        """Получить полную информацию о версии"""
        # Обновляем текущую версию каждый раз при запросе
        self.current_version = self._get_current_version()
        return {
            'current_version': self.current_version,
            'github_repo': self.github_repo,
            'github_url': f"https://github.com/{self.github_repo}",
            'last_check': datetime.now().isoformat()
        }
    
    async def check_for_updates(self) -> Dict:
        """Проверить наличие обновлений"""
        # Обновляем текущую версию каждый раз при запросе
        self.current_version = self._get_current_version()
        latest_info = await self.get_latest_version()
        
        if not latest_info:
            return {
                'current_version': self.current_version,
                'latest_version': None,
                'update_available': False,
                'error': 'Не удалось получить информацию о последней версии'
            }
        
        update_available = self.is_update_available(latest_info['latest_version'])
        
        return {
            'current_version': self.current_version,
            'latest_version': latest_info['latest_version'],
            'latest_name': latest_info['latest_name'],
            'latest_body': latest_info['latest_body'],
            'latest_url': latest_info['latest_url'],
            'published_at': latest_info['published_at'],
            'prerelease': latest_info['prerelease'],
            'update_available': update_available,
            'error': None
        }

# Глобальный экземпляр
version_manager = VersionManager()
