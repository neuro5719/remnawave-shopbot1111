"""
API для проверки лицензий и раздачи обновлений
"""
import os
import logging
from pathlib import Path
from flask import Blueprint, request, jsonify, send_file
from functools import wraps
import hashlib
import platform

from ..data_manager.license_manager import LicenseManager
from ..data_manager.database import DB_FILE

logger = logging.getLogger(__name__)

# Создаем Blueprint для API лицензий
license_api = Blueprint('license_api', __name__, url_prefix='/api/v1')

# Инициализация менеджера лицензий
license_manager = LicenseManager(DB_FILE)


def generate_server_fingerprint() -> str:
    """Генерация уникального отпечатка сервера"""
    try:
        # Собираем информацию о системе
        info_parts = [
            platform.node(),  # Имя хоста
            platform.machine(),  # Архитектура
            platform.processor(),  # Процессор
        ]
        
        # Пытаемся получить MAC адрес
        try:
            import uuid
            mac = ':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff) 
                           for elements in range(0, 2*6, 2)][::-1])
            info_parts.append(mac)
        except:
            pass
        
        # Создаем хеш
        fingerprint_data = '|'.join(filter(None, info_parts))
        return hashlib.sha256(fingerprint_data.encode()).hexdigest()
    except Exception as e:
        logger.error(f"Ошибка генерации отпечатка сервера: {e}")
        return hashlib.sha256(str(os.urandom(32)).encode()).hexdigest()


@license_api.route('/license/validate', methods=['POST'])
def validate_license():
    """Проверка лицензионного ключа"""
    try:
        data = request.get_json()
        
        if not data or 'license_key' not in data:
            logger.warning(f"[ЛИЦЕНЗИЯ] ❌ Отсутствует ключ от {request.remote_addr}")
            return jsonify({
                'valid': False,
                'message': 'Лицензионный ключ не предоставлен'
            }), 400
        
        license_key = data['license_key']
        server_fingerprint = data.get('server_fingerprint') or generate_server_fingerprint()
        server_ip = request.remote_addr
        user_agent = request.headers.get('User-Agent', 'unknown')
        version = data.get('version', 'unknown')
        
        valid, message, license_info = license_manager.validate_license(
            license_key=license_key,
            server_fingerprint=server_fingerprint,
            server_ip=server_ip,
            version=version
        )
        
        # Логируем проверку
        result = 'SUCCESS' if valid else 'FAILED'
        license_manager.log_license_check(
            license_key=license_key,
            server_fingerprint=server_fingerprint,
            ip_address=server_ip,
            user_agent=user_agent,
            version=version,
            result=result,
            message=message
        )
        
        # Компактный лог на русском
        status_icon = '✓' if valid else '✗'
        logger.info(f"[ЛИЦЕНЗИЯ] {status_icon} {license_key[:8]}... | {server_ip} | v{version} | {message}")
        
        response_data = {
            'valid': valid,
            'message': message,
            'server_fingerprint': server_fingerprint
        }
        
        if license_info:
            response_data['license_info'] = license_info
        
        status_code = 200 if valid else 403
        return jsonify(response_data), status_code
        
    except Exception as e:
        logger.error(f"[ЛИЦЕНЗИЯ] ❌ Ошибка проверки: {e}", exc_info=True)
        # Логируем ошибку
        try:
            license_manager.log_license_check(
                license_key=data.get('license_key', 'unknown') if data else 'unknown',
                server_fingerprint=data.get('server_fingerprint', 'unknown') if data else 'unknown',
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent', 'unknown'),
                version=data.get('version', 'unknown') if data else 'unknown',
                result='ERROR',
                message=str(e)
            )
        except Exception as log_error:
            logger.error(f"[ЛИЦЕНЗИЯ] ⚠️ Не удалось записать лог: {log_error}")
        
        return jsonify({
            'valid': False,
            'message': f'Ошибка сервера: {str(e)}'
        }), 500


@license_api.route('/license/check-update', methods=['POST'])
def check_update():
    """Проверка доступности обновлений"""
    try:
        data = request.get_json()
        
        if not data or 'license_key' not in data:
            return jsonify({
                'error': 'Лицензионный ключ не предоставлен'
            }), 400
        
        license_key = data['license_key']
        server_fingerprint = data.get('server_fingerprint') or generate_server_fingerprint()
        current_version = data.get('current_version', '0.0.0')
        
        # Проверяем валидность лицензии
        valid, message, license_info = license_manager.validate_license(
            license_key=license_key,
            server_fingerprint=server_fingerprint,
            server_ip=request.remote_addr,
            version=current_version
        )
        
        if not valid:
            return jsonify({
                'error': message,
                'valid': False
            }), 403
        
        # Получаем информацию о последней версии
        license_type = license_info.get('license_type', 'standard')
        latest_version = license_manager.get_latest_version(license_type)
        
        if not latest_version:
            return jsonify({
                'update_available': False,
                'message': 'Информация о обновлениях недоступна'
            })
        
        # Сравниваем версии
        def compare_versions(v1: str, v2: str) -> int:
            """Возвращает 1 если v1 > v2, -1 если v1 < v2, 0 если равны"""
            try:
                parts1 = [int(x) for x in v1.split('.')]
                parts2 = [int(x) for x in v2.split('.')]
                
                max_len = max(len(parts1), len(parts2))
                parts1.extend([0] * (max_len - len(parts1)))
                parts2.extend([0] * (max_len - len(parts2)))
                
                if parts1 > parts2:
                    return 1
                elif parts1 < parts2:
                    return -1
                return 0
            except:
                return 0
        
        update_available = compare_versions(latest_version['version'], current_version) > 0
        
        response = {
            'update_available': update_available,
            'current_version': current_version,
            'latest_version': latest_version['version'],
            'changelog': latest_version.get('changelog', ''),
            'release_date': latest_version.get('release_date', ''),
            'download_url': f"/api/v1/license/download/{latest_version['version']}" if update_available else None
        }
        
        return jsonify(response)
        
    except Exception as e:
        logger.error(f"Ошибка проверки обновлений: {e}")
        return jsonify({
            'error': f'Ошибка сервера: {str(e)}'
        }), 500


@license_api.route('/license/download/<version>', methods=['GET', 'POST'])
def download_update(version: str):
    """Скачивание файла обновления"""
    try:
        # Получаем лицензионный ключ из заголовков или параметров
        license_key = None
        server_fingerprint = None
        
        if request.method == 'POST':
            data = request.get_json()
            license_key = data.get('license_key')
            server_fingerprint = data.get('server_fingerprint')
        else:
            license_key = request.args.get('license_key') or request.headers.get('X-License-Key')
            server_fingerprint = request.args.get('server_fingerprint') or request.headers.get('X-Server-Fingerprint')
        
        if not license_key:
            return jsonify({
                'error': 'Лицензионный ключ не предоставлен'
            }), 400
        
        if not server_fingerprint:
            server_fingerprint = generate_server_fingerprint()
        
        # Проверяем лицензию
        valid, message, license_info = license_manager.validate_license(
            license_key=license_key,
            server_fingerprint=server_fingerprint,
            server_ip=request.remote_addr,
            version=version
        )
        
        if not valid:
            return jsonify({
                'error': message,
                'valid': False
            }), 403
        
        # Получаем информацию о версии
        conn = __import__('sqlite3').connect(license_manager.db_path)
        conn.row_factory = __import__('sqlite3').Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM update_versions WHERE version = ?
        """, (version,))
        
        version_info = cursor.fetchone()
        conn.close()
        
        if not version_info:
            return jsonify({
                'error': 'Версия не найдена'
            }), 404
        
        version_data = dict(version_info)
        
        # Проверяем наличие файла
        if version_data.get('file_path'):
            file_path = Path(version_data['file_path'])
            if file_path.exists():
                logger.info(f"Скачивание обновления {version} для лицензии {license_key[:8]}...")
                return send_file(
                    file_path,
                    as_attachment=True,
                    download_name=f"remnawave-shopbot-{version}.tar.gz"
                )
        
        # Если файла нет, возвращаем URL для скачивания
        if version_data.get('download_url'):
            return jsonify({
                'download_url': version_data['download_url'],
                'file_hash': version_data.get('file_hash')
            })
        
        return jsonify({
            'error': 'Файл обновления недоступен'
        }), 404
        
    except Exception as e:
        logger.error(f"Ошибка скачивания обновления: {e}")
        return jsonify({
            'error': f'Ошибка сервера: {str(e)}'
        }), 500


@license_api.route('/license/info', methods=['POST'])
def license_info():
    """Получение информации о лицензии"""
    try:
        data = request.get_json()
        
        if not data or 'license_key' not in data:
            return jsonify({
                'error': 'Лицензионный ключ не предоставлен'
            }), 400
        
        license_key = data['license_key']
        
        # Получаем активации
        activations = license_manager.get_license_activations(license_key)
        
        # Получаем информацию о лицензии через валидацию
        server_fingerprint = data.get('server_fingerprint') or generate_server_fingerprint()
        valid, message, license_data = license_manager.validate_license(
            license_key=license_key,
            server_fingerprint=server_fingerprint,
            server_ip=request.remote_addr
        )
        
        response = {
            'valid': valid,
            'message': message,
            'activations': activations
        }
        
        if license_data:
            response['license_info'] = license_data
        
        return jsonify(response)
        
    except Exception as e:
        logger.error(f"Ошибка получения информации о лицензии: {e}")
        return jsonify({
            'error': f'Ошибка сервера: {str(e)}'
        }), 500


@license_api.route('/health', methods=['GET'])
def health_check():
    """Проверка работоспособности API"""
    return jsonify({
        'status': 'ok',
        'service': 'license-api',
        'version': '1.0.0'
    })

