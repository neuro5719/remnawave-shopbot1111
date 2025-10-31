import sqlite3
import secrets
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
import logging
from typing import Optional, Dict, List, Tuple

logger = logging.getLogger(__name__)


class LicenseManager:
    """Упрощенное управление лицензиями"""
    
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Инициализация таблиц"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Таблица лицензий (упрощенная, без типов)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS license_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_key TEXT UNIQUE NOT NULL,
                    key_hash TEXT UNIQUE NOT NULL,
                    customer_name TEXT,
                    customer_email TEXT,
                    max_activations INTEGER DEFAULT 1,
                    current_activations INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    expires_at TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    notes TEXT
                )
            """)
            
            # Таблица активаций
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS license_activations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    server_fingerprint TEXT NOT NULL,
                    server_ip TEXT,
                    activated_at TEXT NOT NULL,
                    last_check_at TEXT,
                    version TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    FOREIGN KEY (license_id) REFERENCES license_keys(id),
                    UNIQUE(license_id, server_fingerprint)
                )
            """)
            
            # Таблица версий (упрощенная, без типов лицензий)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS update_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version TEXT UNIQUE NOT NULL,
                    release_date TEXT NOT NULL,
                    changelog TEXT,
                    download_url TEXT,
                    file_path TEXT,
                    file_hash TEXT,
                    is_stable BOOLEAN DEFAULT 1,
                    project_type TEXT DEFAULT 'remnawave-shopbot',
                    created_at TEXT NOT NULL
                )
            """)
            
            # Добавляем поле project_type если его нет (для существующих баз)
            try:
                cursor.execute("ALTER TABLE update_versions ADD COLUMN project_type TEXT DEFAULT 'remnawave-shopbot'")
                conn.commit()
            except sqlite3.OperationalError:
                # Колонка уже существует
                pass
            
            # Таблица логов проверки лицензий
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS license_check_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    license_key TEXT NOT NULL,
                    server_fingerprint TEXT NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    version TEXT,
                    result TEXT NOT NULL,
                    message TEXT,
                    FOREIGN KEY (license_key) REFERENCES license_keys(license_key)
                )
            """)
            
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_license_key ON license_keys(license_key)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_key_hash ON license_keys(key_hash)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_check_timestamp ON license_check_logs(timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_check_license ON license_check_logs(license_key)")
            
            conn.commit()
            conn.close()
            logger.info("База данных лицензий инициализирована")
        except Exception as e:
            logger.error(f"Ошибка инициализации БД: {e}")
            raise
    
    def _generate_key(self) -> str:
        """Генерация ключа"""
        raw_key = secrets.token_hex(32)
        parts = []
        for i in range(0, len(raw_key), 4):
            parts.append(raw_key[i:i+4].upper())
        return '-'.join(parts[:8])
    
    def _hash_key(self, key: str) -> str:
        """Хеширование ключа"""
        return hashlib.sha256(key.encode()).hexdigest()
    
    def generate_license(
        self,
        customer_name: Optional[str] = None,
        customer_email: Optional[str] = None,
        max_activations: int = 1,
        expires_days: Optional[int] = None,
        notes: Optional[str] = None
    ) -> Tuple[bool, str, Optional[str]]:
        """Генерация лицензии"""
        try:
            license_key = self._generate_key()
            key_hash = self._hash_key(license_key)
            created_at = datetime.now().isoformat()
            expires_at = None
            
            if expires_days:
                expires_at = (datetime.now() + timedelta(days=expires_days)).isoformat()
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO license_keys 
                (license_key, key_hash, customer_name, customer_email, max_activations, 
                 created_at, expires_at, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (license_key, key_hash, customer_name, customer_email, max_activations,
                  created_at, expires_at, notes))
            
            conn.commit()
            conn.close()
            
            logger.info(f"Создан ключ для {customer_email or 'неизвестно'}")
            return True, "Лицензия создана", license_key
            
        except Exception as e:
            logger.error(f"Ошибка создания лицензии: {e}")
            return False, f"Ошибка: {str(e)}", None
    
    def validate_license(
        self,
        license_key: str,
        server_fingerprint: str,
        server_ip: Optional[str] = None,
        version: Optional[str] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """Проверка лицензии"""
        try:
            key_hash = self._hash_key(license_key)
            
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("SELECT * FROM license_keys WHERE key_hash = ?", (key_hash,))
            license_row = cursor.fetchone()
            
            if not license_row:
                conn.close()
                return False, "Неверный ключ", None
            
            license_data = dict(license_row)
            
            if not license_data['is_active']:
                conn.close()
                return False, "Лицензия деактивирована", None
            
            if license_data['expires_at']:
                expires = datetime.fromisoformat(license_data['expires_at'])
                if datetime.now() > expires:
                    conn.close()
                    return False, "Срок действия истек", None
            
            # Проверка существующей активации
            cursor.execute("""
                SELECT * FROM license_activations 
                WHERE license_id = ? AND server_fingerprint = ?
            """, (license_data['id'], server_fingerprint))
            
            existing = cursor.fetchone()
            
            if existing:
                cursor.execute("""
                    UPDATE license_activations
                    SET last_check_at = ?, version = ?, server_ip = ?
                    WHERE id = ?
                """, (datetime.now().isoformat(), version, server_ip, existing['id']))
                conn.commit()
                conn.close()
                return True, "Лицензия активна", {
                    'expires_at': license_data['expires_at'],
                    'max_activations': license_data['max_activations'],
                    'current_activations': license_data['current_activations']
                }
            
            # Проверка лимита
            if license_data['current_activations'] >= license_data['max_activations']:
                conn.close()
                return False, f"Превышен лимит активаций ({license_data['max_activations']})", None
            
            # Новая активация
            cursor.execute("""
                INSERT INTO license_activations
                (license_id, server_fingerprint, server_ip, activated_at, last_check_at, version)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (license_data['id'], server_fingerprint, server_ip, 
                  datetime.now().isoformat(), datetime.now().isoformat(), version))
            
            cursor.execute("""
                UPDATE license_keys
                SET current_activations = current_activations + 1
                WHERE id = ?
            """, (license_data['id'],))
            
            conn.commit()
            conn.close()
            
            return True, "Лицензия активирована", {
                'expires_at': license_data['expires_at'],
                'max_activations': license_data['max_activations'],
                'current_activations': license_data['current_activations'] + 1
            }
            
        except Exception as e:
            logger.error(f"Ошибка проверки: {e}")
            return False, f"Ошибка: {str(e)}", None
    
    def get_all_licenses(self) -> List[Dict]:
        """Получить все лицензии"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT l.*, 
                       (SELECT COUNT(*) FROM license_activations WHERE license_id = l.id AND is_active = 1) as active_count
                FROM license_keys l
                ORDER BY l.created_at DESC
            """)
            
            licenses = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return licenses
        except Exception as e:
            logger.error(f"Ошибка получения лицензий: {e}")
            return []
    
    def get_license_activations(self, license_key: str) -> List[Dict]:
        """Получить активации"""
        try:
            key_hash = self._hash_key(license_key)
            
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT a.* FROM license_activations a
                JOIN license_keys l ON a.license_id = l.id
                WHERE l.key_hash = ?
                ORDER BY a.activated_at DESC
            """, (key_hash,))
            
            activations = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return activations
        except Exception as e:
            logger.error(f"Ошибка получения активаций: {e}")
            return []
    
    def deactivate_license(self, license_key: str, server_fingerprint: Optional[str] = None) -> Tuple[bool, str]:
        """Деактивация"""
        try:
            key_hash = self._hash_key(license_key)
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("SELECT id FROM license_keys WHERE key_hash = ?", (key_hash,))
            license_row = cursor.fetchone()
            
            if not license_row:
                conn.close()
                return False, "Лицензия не найдена"
            
            license_id = license_row[0]
            
            if server_fingerprint:
                cursor.execute("""
                    UPDATE license_activations
                    SET is_active = 0
                    WHERE license_id = ? AND server_fingerprint = ?
                """, (license_id, server_fingerprint))
                
                cursor.execute("""
                    UPDATE license_keys
                    SET current_activations = MAX(0, current_activations - 1)
                    WHERE id = ?
                """, (license_id,))
                message = "Активация отозвана"
            else:
                cursor.execute("UPDATE license_keys SET is_active = 0 WHERE id = ?", (license_id,))
                cursor.execute("UPDATE license_activations SET is_active = 0 WHERE license_id = ?", (license_id,))
                message = "Лицензия деактивирована"
            
            conn.commit()
            conn.close()
            return True, message
        except Exception as e:
            logger.error(f"Ошибка деактивации: {e}")
            return False, f"Ошибка: {str(e)}"
    
    def add_update_version(
        self,
        version: str,
        changelog: str,
        file_path: Optional[str] = None,
        download_url: Optional[str] = None,
        is_stable: bool = True,
        project_type: str = 'remnawave-shopbot'
    ) -> Tuple[bool, str]:
        """Добавить версию обновления"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            file_hash = None
            if file_path and Path(file_path).exists():
                hash_obj = hashlib.sha256()
                with open(file_path, 'rb') as f:
                    for chunk in iter(lambda: f.read(4096), b''):
                        hash_obj.update(chunk)
                file_hash = hash_obj.hexdigest()
            
            cursor.execute("""
                INSERT INTO update_versions
                (version, release_date, changelog, download_url, file_path, file_hash, is_stable, project_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (version, datetime.now().isoformat(), changelog, download_url,
                  file_path, file_hash, is_stable, project_type, datetime.now().isoformat()))
            
            conn.commit()
            conn.close()
            return True, "Версия добавлена"
        except sqlite3.IntegrityError:
            return False, "Версия уже существует"
        except Exception as e:
            logger.error(f"Ошибка добавления версии: {e}")
            return False, f"Ошибка: {str(e)}"
    
    def get_latest_version(self) -> Optional[Dict]:
        """Получить последнюю версию"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM update_versions
                WHERE is_stable = 1
                ORDER BY release_date DESC
                LIMIT 1
            """)
            
            version = cursor.fetchone()
            conn.close()
            return dict(version) if version else None
        except Exception as e:
            logger.error(f"Ошибка получения версии: {e}")
            return None
    
    def log_license_check(
        self,
        license_key: str,
        server_fingerprint: str,
        ip_address: str,
        user_agent: Optional[str],
        version: Optional[str],
        result: str,
        message: str
    ) -> bool:
        """Логирование проверки лицензии"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO license_check_logs 
                (timestamp, license_key, server_fingerprint, ip_address, user_agent, version, result, message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now().isoformat(),
                license_key[:8] + '...',  # Сохраняем только первые 8 символов для безопасности
                server_fingerprint[:16] + '...',  # Сокращенный fingerprint
                ip_address,
                user_agent,
                version,
                result,
                message
            ))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Ошибка логирования проверки лицензии: {e}")
            return False
    
    def get_license_check_logs(self, limit: int = 100, offset: int = 0) -> List[Dict]:
        """Получить логи проверок лицензий"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM license_check_logs
                ORDER BY timestamp DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
            
            logs = cursor.fetchall()
            conn.close()
            return [dict(log) for log in logs]
        except Exception as e:
            logger.error(f"Ошибка получения логов: {e}")
            return []

