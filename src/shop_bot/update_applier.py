"""
Модуль применения обновлений с поддержкой множества форматов
"""
import os
import logging
import shutil
import tarfile
import zipfile
import hashlib
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class UpdateApplier:
    """Применение обновлений с поддержкой tar.gz, zip, rar"""
    
    def __init__(self, project_root: Optional[Path] = None):
        if project_root is None:
            self.project_root = Path(__file__).parent.parent.parent
        else:
            self.project_root = Path(project_root)
        
        self.backup_dir = None
        self.protected_files = [
            'users.db',
            'users-*.db',
            '.env',
            '.license',
            'license_key',
            'server_fingerprint'
        ]
        
        self.protected_dirs = [
            'backups',
            'updates',
            '.git',
            '__pycache__',
            'venv',
            'env'
        ]
    
    def _calculate_file_hash(self, file_path: Path) -> str:
        """Вычислить SHA256 хеш файла"""
        try:
            hash_obj = hashlib.sha256()
            with open(file_path, 'rb') as f:
                for chunk in iter(lambda: f.read(4096), b''):
                    hash_obj.update(chunk)
            return hash_obj.hexdigest()
        except Exception as e:
            logger.error(f"Ошибка вычисления хеша {file_path}: {e}")
            return ""
    
    def _is_protected(self, path: Path) -> bool:
        """Проверить, является ли путь защищенным"""
        path_str = str(path)
        
        for protected_dir in self.protected_dirs:
            if protected_dir in path_str:
                return True
        
        for pattern in self.protected_files:
            if '*' in pattern:
                prefix = pattern.split('*')[0]
                suffix = pattern.split('*')[-1] if len(pattern.split('*')) > 1 else ''
                if path.name.startswith(prefix) and path.name.endswith(suffix):
                    return True
            elif path.name == pattern:
                return True
        
        return False
    
    def _extract_archive(self, archive_path: Path, extract_to: Path) -> Tuple[bool, str]:
        """Извлечь архив (поддерживает tar.gz, zip, rar)"""
        try:
            archive_name = archive_path.name.lower()
            
            if archive_name.endswith('.tar.gz') or archive_name.endswith('.tgz'):
                with tarfile.open(archive_path, 'r:gz') as tar:
                    tar.extractall(extract_to)
                return True, "Распаковано (tar.gz)"
            
            elif archive_name.endswith('.zip'):
                with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                    zip_ref.extractall(extract_to)
                return True, "Распаковано (zip)"
            
            elif archive_name.endswith('.rar'):
                # Попытка использовать rarfile (если установлен)
                try:
                    import rarfile
                    with rarfile.RarFile(archive_path, 'r') as rar_ref:
                        rar_ref.extractall(extract_to)
                    return True, "Распаковано (rar)"
                except ImportError:
                    # Попытка использовать unrar через subprocess
                    import subprocess
                    try:
                        subprocess.run(['unrar', 'x', '-y', str(archive_path), str(extract_to)],
                                      check=True, capture_output=True)
                        return True, "Распаковано (rar через unrar)"
                    except (subprocess.CalledProcessError, FileNotFoundError):
                        return False, "Ошибка: для RAR архивов установите rarfile (pip install rarfile) или unrar"
            
            else:
                return False, f"Неподдерживаемый формат: {archive_path.suffix}"
        
        except Exception as e:
            logger.error(f"Ошибка распаковки: {e}")
            return False, f"Ошибка распаковки: {str(e)}"
    
    def analyze_archive(self, archive_path: Path) -> Tuple[bool, Dict]:
        """Анализ архива обновления"""
        try:
            import tempfile
            
            temp_dir = Path(tempfile.mkdtemp())
            
            # Распаковываем
            success, msg = self._extract_archive(archive_path, temp_dir)
            if not success:
                shutil.rmtree(temp_dir)
                return False, {'error': msg}
            
            # Находим корневую директорию
            extracted_items = list(temp_dir.iterdir())
            if len(extracted_items) == 1 and extracted_items[0].is_dir():
                update_root = extracted_items[0]
            else:
                update_root = temp_dir
            
            analysis = {
                'new_files': [],
                'modified_files': [],
                'deleted_files': [],
                'unchanged_files': [],
                'total_size': 0
            }
            
            # Список файлов в обновлении
            update_files = {}
            for item in update_root.rglob('*'):
                if item.is_file() and not self._is_protected(item):
                    rel_path = item.relative_to(update_root)
                    update_files[rel_path] = item
            
            # Сравниваем
            for rel_path, update_file in update_files.items():
                current_file = self.project_root / rel_path
                file_size = update_file.stat().st_size
                analysis['total_size'] += file_size
                
                if current_file.exists():
                    current_hash = self._calculate_file_hash(current_file)
                    update_hash = self._calculate_file_hash(update_file)
                    
                    if current_hash != update_hash:
                        analysis['modified_files'].append({
                            'path': str(rel_path),
                            'size': file_size,
                            'current_hash': current_hash[:8],
                            'new_hash': update_hash[:8]
                        })
                    else:
                        analysis['unchanged_files'].append({
                            'path': str(rel_path),
                            'size': file_size
                        })
                else:
                    analysis['new_files'].append({
                        'path': str(rel_path),
                        'size': file_size
                    })
            
            shutil.rmtree(temp_dir)
            return True, analysis
            
        except Exception as e:
            logger.error(f"Ошибка анализа: {e}")
            return False, {'error': str(e)}
    
    def create_backup(self) -> Tuple[bool, str, Optional[Path]]:
        """Создать резервную копию"""
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            self.backup_dir = self.project_root.parent / f"backup_{timestamp}"
            
            logger.info(f"Создание резервной копии в {self.backup_dir}")
            
            def ignore_patterns(directory, files):
                ignored = []
                for f in files:
                    if f in self.protected_dirs or any(p in f for p in ['*.pyc', '__pycache__']):
                        ignored.append(f)
                return ignored
            
            shutil.copytree(
                self.project_root,
                self.backup_dir,
                ignore=ignore_patterns
            )
            
            return True, f"Резервная копия создана: {self.backup_dir}", self.backup_dir
            
        except Exception as e:
            logger.error(f"Ошибка создания резервной копии: {e}")
            return False, f"Ошибка: {str(e)}", None
    
    def apply_update(self, archive_path: Path, analysis: Dict) -> Tuple[bool, str, List[str]]:
        """Применить обновление"""
        applied_files = []
        
        try:
            import tempfile
            
            # Резервная копия
            success, msg, backup_path = self.create_backup()
            if not success:
                return False, f"Ошибка резервной копии: {msg}", []
            
            # Распаковка
            temp_dir = Path(tempfile.mkdtemp())
            logger.info(f"Распаковка обновления в {temp_dir}")
            
            success, msg = self._extract_archive(archive_path, temp_dir)
            if not success:
                shutil.rmtree(temp_dir)
                return False, msg, []
            
            extracted_items = list(temp_dir.iterdir())
            if len(extracted_items) == 1 and extracted_items[0].is_dir():
                update_root = extracted_items[0]
            else:
                update_root = temp_dir
            
            # Применяем файлы
            files_to_copy = analysis['new_files'] + analysis['modified_files']
            
            for file_info in files_to_copy:
                file_path = Path(file_info['path'])
                source = update_root / file_path
                dest = self.project_root / file_path
                
                if not source.exists():
                    logger.warning(f"Файл не найден: {file_path}")
                    continue
                
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
                applied_files.append(str(file_path))
                logger.info(f"Применен: {file_path}")
            
            shutil.rmtree(temp_dir)
            
            message = f"Обновление применено!\n"
            message += f"Обновлено файлов: {len(applied_files)}\n"
            message += f"Резервная копия: {backup_path}"
            
            return True, message, applied_files
            
        except Exception as e:
            logger.error(f"Ошибка применения: {e}")
            
            if self.backup_dir and self.backup_dir.exists():
                logger.info("Восстановление из резервной копии...")
                try:
                    for file_path in applied_files:
                        backup_file = self.backup_dir / file_path
                        dest_file = self.project_root / file_path
                        if backup_file.exists():
                            shutil.copy2(backup_file, dest_file)
                    
                    return False, f"Ошибка применения. Восстановлено из резервной копии. Ошибка: {str(e)}", []
                except Exception as restore_error:
                    logger.error(f"Ошибка восстановления: {restore_error}")
                    return False, f"Критическая ошибка! Не удалось восстановить: {restore_error}", []
            
            return False, f"Ошибка: {str(e)}", []


# Глобальный экземпляр
update_applier = UpdateApplier()
