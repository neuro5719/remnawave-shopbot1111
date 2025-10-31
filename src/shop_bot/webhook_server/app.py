import os
import logging
import asyncio
import json
import hashlib
import html as html_escape
import base64
import time
import uuid
from hmac import compare_digest
from datetime import datetime, timezone, timedelta
from functools import wraps
from math import ceil
from flask import Flask, request, render_template, redirect, url_for, flash, session, current_app, jsonify, send_file
from flask_wtf.csrf import CSRFProtect, generate_csrf
import secrets
import urllib.parse
import urllib.request

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger('werkzeug').setLevel(logging.WARNING)

# Режим лицензионного сервера (только для главного сервера с лицензиями)
LICENSE_SERVER_MODE = os.getenv('LICENSE_SERVER_MODE', 'false').lower() == 'true'

from shop_bot.modules import remnawave_api
from shop_bot.bot import handlers
from shop_bot.bot import keyboards
from aiogram.utils.keyboard import InlineKeyboardBuilder
from shop_bot.support_bot_controller import SupportBotController
from shop_bot.data_manager import speedtest_runner
from shop_bot.data_manager import resource_monitor
from shop_bot.data_manager import backup_manager
from shop_bot.data_manager import remnawave_repository as rw_repo
from shop_bot.version_manager import version_manager
from shop_bot.data_manager.database import get_recent_users, get_recent_transactions, format_time_ago
from shop_bot.data_manager.remnawave_repository import (
    get_all_settings, update_setting, get_all_hosts, get_plans_for_host,
    create_host, delete_host, create_plan, delete_plan, update_plan, get_user_count,
    get_total_keys_count, get_total_spent_sum, get_daily_stats_for_charts,
    get_recent_transactions, get_paginated_transactions, get_all_users, get_user_keys,
    ban_user, unban_user, delete_user_keys, get_setting, find_and_complete_ton_transaction,
    find_and_complete_pending_transaction,
    get_tickets_paginated, get_open_tickets_count, get_ticket, get_ticket_messages,
    add_support_message, set_ticket_status, delete_ticket,
    get_closed_tickets_count, get_all_tickets_count, update_host_subscription_url,
    update_host_url, update_host_name, update_host_ssh_settings, get_latest_speedtest, get_speedtests,
    get_all_keys, get_keys_for_user, delete_key_by_id, update_key_comment,
    get_balance, adjust_user_balance, get_referrals_for_user,

    get_users_paginated, get_keys_counts_for_users, get_users_keys_status,

    get_all_ssh_targets, get_ssh_target, create_ssh_target, update_ssh_target_fields, delete_ssh_target,
    get_user
)
from shop_bot.data_manager.database import (
    get_button_configs, create_button_config, update_button_config, 
    delete_button_config, reorder_button_configs, reset_button_configs_to_default
)
from shop_bot.data_manager.database import update_host_remnawave_settings, get_plan_by_id
from shop_bot.data_manager.database import init_server_metrics_table, save_server_metrics, get_server_metrics, cleanup_old_metrics

def _parse_size_to_bytes(size_str: str) -> int:
    """Парсит строку размера (например, '20G', '500M', '1T') в байты"""
    if not size_str or size_str == '0':
        return 0
    
    size_str = size_str.upper().strip()
    if size_str.endswith('G'):
        return int(float(size_str[:-1]) * 1024 * 1024 * 1024)
    elif size_str.endswith('M'):
        return int(float(size_str[:-1]) * 1024 * 1024)
    elif size_str.endswith('K'):
        return int(float(size_str[:-1]) * 1024)
    elif size_str.endswith('T'):
        return int(float(size_str[:-1]) * 1024 * 1024 * 1024 * 1024)
    else:
        try:
            return int(float(size_str))
        except:
            return 0

_bot_controller = None
_support_bot_controller = SupportBotController()

ALL_SETTINGS_KEYS = [
    "panel_login", "panel_password", "about_text", "terms_url", "privacy_url",
    "support_user", "support_text", "channel_url", "telegram_bot_token",
    "telegram_bot_username", "admin_telegram_id", "yookassa_shop_id",
    "yookassa_secret_key", "sbp_enabled", "receipt_email", "cryptobot_token",
    "heleket_merchant_id", "heleket_api_key", "domain", "referral_percentage",
    "referral_discount", "ton_wallet_address", "tonapi_key", "force_subscription", "trial_enabled", "trial_duration_days", "enable_referrals", "minimum_withdrawal",

    "enable_fixed_referral_bonus", "fixed_referral_bonus_amount",

    "referral_reward_type", "referral_on_start_referrer_amount",
    "support_forum_chat_id",
    "support_bot_token", "support_bot_username",

    "panel_brand_title",

    "main_menu_text", "howto_intro_text",
    "howto_android_text", "howto_ios_text", "howto_windows_text", "howto_linux_text",

    "btn_trial_text", "btn_profile_text", "btn_my_keys_text", "btn_buy_key_text", "btn_topup_text",
    "btn_referral_text", "btn_support_text", "btn_about_text", "btn_speed_text", "btn_howto_text",
    "btn_admin_text", "btn_back_to_menu_text",

    "backup_interval_days",

    "monitoring_enabled", "monitoring_interval_sec",
    "monitoring_cpu_threshold", "monitoring_mem_threshold", "monitoring_disk_threshold",
    "monitoring_alert_cooldown_sec",

    "yoomoney_enabled", "yoomoney_wallet", "yoomoney_secret", "stars_per_rub", "stars_enabled",

    "yoomoney_api_token", "yoomoney_client_id", "yoomoney_client_secret", "yoomoney_redirect_uri",
    
    "notification_sound_enabled",
]

def create_webhook_app(bot_controller_instance):
    global _bot_controller
    _bot_controller = bot_controller_instance

    app_file_path = os.path.abspath(__file__)
    app_dir = os.path.dirname(app_file_path)
    template_dir = os.path.join(app_dir, 'templates')
    template_file = os.path.join(template_dir, 'login.html')

    logger.debug("--- ДИАГНОСТИЧЕСКАЯ ИНФОРМАЦИЯ ---")
    logger.debug(f"Текущая рабочая директория: {os.getcwd()}")
    logger.debug(f"Путь к исполняемому app.py: {app_file_path}")
    logger.debug(f"Директория app.py: {app_dir}")
    logger.debug(f"Ожидаемая директория шаблонов: {template_dir}")
    logger.debug(f"Ожидаемый путь к login.html: {template_file}")
    logger.debug(f"Директория шаблонов существует? -> {os.path.isdir(template_dir)}")
    logger.debug(f"Файл login.html существует? -> {os.path.isfile(template_file)}")
    logger.debug("--- КОНЕЦ ДИАГНОСТИКИ ---")
    
    flask_app = Flask(
        __name__,
        template_folder='templates',
        static_folder='static'
    )
    

    flask_app.config['SECRET_KEY'] = os.getenv('SHOPBOT_SECRET_KEY') or secrets.token_hex(32)
    flask_app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
    # Увеличить лимит размера загружаемых файлов до 100MB
    flask_app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB

    # Initialize server metrics table
    init_server_metrics_table()

    csrf = CSRFProtect()
    csrf.init_app(flask_app)
    
    # Храним ссылку на csrf для использования в decorators
    flask_app.csrf = csrf
    
    # Регистрируем Blueprint для API лицензий
    from .license_api import license_api
    csrf.exempt(license_api)  # Освобождаем API от CSRF защиты
    flask_app.register_blueprint(license_api)
    logger.info("License API blueprint registered")


    def _handle_promo_after_payment(metadata: dict) -> None:
        try:
            promo_code = (metadata.get('promo_code') or '').strip()
        except Exception:
            promo_code = ''
        if not promo_code:
            return
        try:
            user_id = int(metadata.get('user_id') or 0)
        except Exception:
            user_id = 0
        try:
            applied_amount = float(metadata.get('promo_discount') or 0)
        except Exception:
            applied_amount = 0.0
        order_id = metadata.get('payment_id') or metadata.get('transaction_id') or None

        promo_info = None
        availability_error = None
        try:
            promo_info = rw_repo.redeem_promo_code(promo_code, user_id, applied_amount=applied_amount, order_id=order_id)
        except Exception as e:
            logger.warning(f"Промо: не удалось активировать код {promo_code}: {e}")

        if promo_info is None:
            try:
                _, availability_error = rw_repo.check_promo_code_available(promo_code, user_id)
            except Exception as e:
                logger.warning(f"Промо: не удалось повторно проверить доступность для {promo_code}: {e}")

        should_deactivate = False
        user_limit_reached = False
        if promo_info:
            try:
                limit_total = promo_info.get('usage_limit_total') or 0
                used_total = promo_info.get('used_total') or 0
                if limit_total and used_total >= limit_total:
                    should_deactivate = True
            except Exception:
                pass
            try:
                limit_user = promo_info.get('usage_limit_per_user') or 0
                user_used = promo_info.get('user_used_count') or 0
                if limit_user and user_used >= limit_user:
                    user_limit_reached = True
            except Exception:
                pass
        else:
            if availability_error == "total_limit_reached":
                should_deactivate = True
            if availability_error == "user_limit_reached":
                user_limit_reached = True

        deact_ok = False
        if should_deactivate:
            try:
                deact_ok = rw_repo.update_promo_code_status(promo_code, is_active=False)
            except Exception as e:
                logger.warning(f"Промо: не удалось деактивировать код {promo_code}: {e}")
                deact_ok = False


        try:
            bot = _bot_controller.get_bot_instance()
            loop = current_app.config.get('EVENT_LOOP')
            try:
                admin_ids = list(rw_repo.get_admin_ids() or [])
            except Exception:
                admin_ids = []
            if bot and loop and loop.is_running() and admin_ids:
                if should_deactivate:
                    status_msg = "Код отключён." if deact_ok else "Не удалось отключить код — проверьте панель."
                elif user_limit_reached:
                    status_msg = "Достигнут лимит на пользователя; код остаётся активным для остальных."
                elif availability_error:
                    status_msg = f"Статус: {availability_error}."
                else:
                    status_msg = "Лимит не достигнут, код остаётся активным."
                text = (
                    f"🎟 Промокод {promo_code} использован пользователем {user_id} на скидку {applied_amount:.2f} RUB. "
                    f"{status_msg}"
                )
                for aid in admin_ids:
                    try:
                        asyncio.run_coroutine_threadsafe(bot.send_message(int(aid), text), loop)
                    except Exception:
                        continue
        except Exception:
            pass

    @flask_app.context_processor
    def inject_current_year():
        settings = get_all_settings()
        return {
            'current_year': datetime.utcnow().year,
            'csrf_token': generate_csrf,
            'notification_sound_enabled': settings.get('notification_sound_enabled', 'true') == 'true',
            'license_server_mode': LICENSE_SERVER_MODE
        }

    def login_required(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'logged_in' not in session:
                return redirect(url_for('login_page'))
            return f(*args, **kwargs)
        return decorated_function
    
    def license_server_required(f):
        """Декоратор для маршрутов, доступных только на лицензионном сервере"""
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not LICENSE_SERVER_MODE:
                return jsonify({'error': 'Эта функция доступна только на лицензионном сервере'}), 403
            return f(*args, **kwargs)
        return decorated_function

    @flask_app.route('/login', methods=['GET', 'POST'])
    def login_page():
        settings = get_all_settings()
        if request.method == 'POST':
            if request.form.get('username') == settings.get("panel_login") and \
               request.form.get('password') == settings.get("panel_password"):
                session['logged_in'] = True

                session.permanent = bool(request.form.get('remember_me'))
                return redirect(url_for('dashboard_page'))
            else:
                flash('Неверный логин или пароль', 'danger')
        return render_template('login.html')

    @flask_app.route('/logout', methods=['POST'])
    @login_required
    def logout_page():
        session.pop('logged_in', None)
        flash('Вы успешно вышли.', 'success')
        return redirect(url_for('login_page'))

    def get_common_template_data():
        bot_status = _bot_controller.get_status()
        support_bot_status = _support_bot_controller.get_status()
        settings = get_all_settings()
        required_for_start = ['telegram_bot_token', 'telegram_bot_username', 'admin_telegram_id']
        required_support_for_start = ['support_bot_token', 'support_bot_username', 'admin_telegram_id']
        all_settings_ok = all(settings.get(key) for key in required_for_start)
        support_settings_ok = all(settings.get(key) for key in required_support_for_start)
        try:
            open_tickets_count = get_open_tickets_count()
            closed_tickets_count = get_closed_tickets_count()
            all_tickets_count = get_all_tickets_count()
        except Exception:
            open_tickets_count = 0
            closed_tickets_count = 0
            all_tickets_count = 0
        return {
            "bot_status": bot_status,
            "all_settings_ok": all_settings_ok,
            "support_bot_status": support_bot_status,
            "support_settings_ok": support_settings_ok,
            "open_tickets_count": open_tickets_count,
            "closed_tickets_count": closed_tickets_count,
            "all_tickets_count": all_tickets_count,
            "brand_title": settings.get('panel_brand_title') or 'Remnawave Control',
            "admin_name": settings.get('admin_name') or 'Admin',
        }

    @flask_app.route('/brand-title', methods=['POST'])
    @login_required
    def update_brand_title_route():
        title = (request.form.get('title') or '').strip()
        if not title:
            return jsonify({"ok": False, "error": "empty"}), 400
        try:
            update_setting('panel_brand_title', title)
            return jsonify({"ok": True, "title": title})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/')
    @login_required
    def index():
        return redirect(url_for('dashboard_page'))

    @flask_app.route('/dashboard')
    @login_required
    def dashboard_page():
        hosts = []
        ssh_targets = []
        try:
            hosts = get_all_hosts()
            ssh_targets = get_all_ssh_targets()
        except Exception:
            hosts = []
            ssh_targets = []
        for h in hosts:
            try:
                h['latest_speedtest'] = get_latest_speedtest(h['host_name'])
            except Exception:
                h['latest_speedtest'] = None
        # Получаем данные за последние 30 дней для расчета процентов
        daily_stats = get_daily_stats_for_charts(days=30)
        
        # Получаем данные за последние 7 дней для недельной статистики
        weekly_stats = get_daily_stats_for_charts(days=7)
        
        # Текущие значения
        current_users = get_user_count()
        current_keys = get_total_keys_count()
        current_spent = get_total_spent_sum()
        current_hosts = len(hosts)
        
        # Данные за сегодня и вчера
        today = datetime.now().strftime('%Y-%m-%d')
        yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        
        # Получаем данные пользователей
        users_data = daily_stats.get('users', {})
        today_users = users_data.get(today, 0)
        yesterday_users = users_data.get(yesterday, 0)
        
        # Получаем данные ключей
        keys_data = daily_stats.get('keys', {})
        today_keys = keys_data.get(today, 0)
        yesterday_keys = keys_data.get(yesterday, 0)
        
        # Получаем данные доходов (нужно добавить в функцию)
        revenue_data = daily_stats.get('revenue', {})
        today_revenue = revenue_data.get(today, 0)
        yesterday_revenue = revenue_data.get(yesterday, 0)
        
        # Недельная статистика
        week_users_data = weekly_stats.get('users', {})
        week_keys_data = weekly_stats.get('keys', {})
        week_revenue_data = weekly_stats.get('revenue', {})
        
        week_users = sum(week_users_data.values()) if week_users_data else 0
        week_keys = sum(week_keys_data.values()) if week_keys_data else 0
        week_revenue = sum(week_revenue_data.values()) if week_revenue_data else 0
        
        # Расчет процентов роста (сравниваем данные за сегодня с данными за вчера)
        user_growth_percent = 0
        if yesterday_users > 0:
            user_growth_percent = ((today_users - yesterday_users) / yesterday_users) * 100
        
        keys_growth_percent = 0
        if yesterday_keys > 0:
            keys_growth_percent = ((today_keys - yesterday_keys) / yesterday_keys) * 100
        
        revenue_growth_percent = 0
        if yesterday_revenue > 0:
            revenue_growth_percent = ((today_revenue - yesterday_revenue) / yesterday_revenue) * 100
        elif today_revenue > 0:
            revenue_growth_percent = 100  # Если вчера было 0, а сегодня есть доход - 100% рост
        
        stats = {
            "user_count": current_users,
            "total_keys": current_keys,
            "total_spent": current_spent,
            "host_count": current_hosts,
            "today_users": today_users,
            "today_keys": today_keys,
            "today_revenue": today_revenue,
            "user_growth_percent": user_growth_percent,
            "keys_growth_percent": keys_growth_percent,
            "revenue_growth_percent": revenue_growth_percent,
            "week_users": week_users,
            "week_keys": week_keys,
            "week_revenue": week_revenue
        }
        
        page = request.args.get('page', 1, type=int)
        per_page = 8
        
        transactions, total_transactions = get_paginated_transactions(page=page, per_page=per_page)
        total_pages = ceil(total_transactions / per_page)
        
        chart_data = get_daily_stats_for_charts(days=30)
        common_data = get_common_template_data()
        
        return render_template(
            'dashboard.html',
            hosts=hosts,
            ssh_targets=ssh_targets,
            stats=stats,
            chart_data=chart_data,
            transactions=transactions,
            current_page=page,
            total_pages=total_pages,
            **common_data
        )

    @flask_app.route('/dashboard/run-speedtests', methods=['POST'])
    @login_required
    def run_speedtests_route():
        try:
            speedtest_runner.run_speedtests_for_all_hosts()
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500


    @flask_app.route('/dashboard/stats.partial')
    @login_required
    def dashboard_stats_partial():
        # Получаем данные за последние 30 дней для расчета процентов
        daily_stats = get_daily_stats_for_charts(days=30)
        
        # Текущие значения
        current_users = get_user_count()
        current_keys = get_total_keys_count()
        current_spent = get_total_spent_sum()
        current_hosts = len(get_all_hosts())
        
        # Данные за сегодня
        users_data = daily_stats.get('users', [])
        keys_data = daily_stats.get('keys', [])
        revenue_data = daily_stats.get('revenue', [])
        
        # Безопасное получение последнего элемента
        try:
            today_users = users_data[-1] if users_data and len(users_data) > 0 else 0
        except (IndexError, KeyError, TypeError):
            today_users = 0
            
        try:
            today_keys = keys_data[-1] if keys_data and len(keys_data) > 0 else 0
        except (IndexError, KeyError, TypeError):
            today_keys = 0
            
        try:
            today_revenue = revenue_data[-1] if revenue_data and len(revenue_data) > 0 else 0
        except (IndexError, KeyError, TypeError):
            today_revenue = 0
        
        # Данные за вчера для расчета процентов
        try:
            yesterday_users = users_data[-2] if users_data and len(users_data) >= 2 else 0
        except (IndexError, KeyError, TypeError):
            yesterday_users = 0
            
        try:
            yesterday_keys = keys_data[-2] if keys_data and len(keys_data) >= 2 else 0
        except (IndexError, KeyError, TypeError):
            yesterday_keys = 0
            
        try:
            yesterday_revenue = revenue_data[-2] if revenue_data and len(revenue_data) >= 2 else 0
        except (IndexError, KeyError, TypeError):
            yesterday_revenue = 0
        
        # Расчет процентов роста (сравниваем данные за сегодня с данными за вчера)
        user_growth_percent = 0
        if yesterday_users > 0:
            user_growth_percent = ((today_users - yesterday_users) / yesterday_users) * 100
        
        keys_growth_percent = 0
        if yesterday_keys > 0:
            keys_growth_percent = ((today_keys - yesterday_keys) / yesterday_keys) * 100
        
        revenue_growth_percent = 0
        if yesterday_revenue > 0:
            revenue_growth_percent = ((today_revenue - yesterday_revenue) / yesterday_revenue) * 100
        elif today_revenue > 0:
            revenue_growth_percent = 100  # Если вчера было 0, а сегодня есть доход - 100% рост
        
        stats = {
            "user_count": current_users,
            "total_keys": current_keys,
            "total_spent": current_spent,
            "host_count": current_hosts,
            "today_users": today_users,
            "today_keys": today_keys,
            "today_revenue": today_revenue,
            "user_growth_percent": user_growth_percent,
            "keys_growth_percent": keys_growth_percent,
            "revenue_growth_percent": revenue_growth_percent
        }
        common_data = get_common_template_data()
        return render_template('partials/dashboard_stats.html', stats=stats, **common_data)

    @flask_app.route('/dashboard/transactions.partial')
    @login_required
    def dashboard_transactions_partial():
        page = request.args.get('page', 1, type=int)
        per_page = 8
        transactions, total_transactions = get_paginated_transactions(page=page, per_page=per_page)
        return render_template('partials/dashboard_transactions.html', transactions=transactions)

    @flask_app.route('/dashboard/charts.json')
    @login_required
    def dashboard_charts_json():
        data = get_daily_stats_for_charts(days=30)
        return jsonify(data)


    @flask_app.route('/monitor')
    @login_required
    def monitor_page():
        hosts = []
        ssh_targets = []
        try:
            hosts = get_all_hosts()
            ssh_targets = get_all_ssh_targets()
        except Exception:
            hosts = []
            ssh_targets = []
        common_data = get_common_template_data()
        return render_template('monitor.html', hosts=hosts, ssh_targets=ssh_targets, **common_data)

    @flask_app.route('/monitor/local.json')
    @login_required
    def monitor_local_json():
        try:
            data = resource_monitor.get_local_metrics()
        except Exception as e:
            data = {"ok": False, "error": str(e)}
        return jsonify(data)

    @flask_app.route('/monitor/host/<path:host_name>.json')
    @login_required
    def monitor_host_json(host_name: str):
        try:
            data = resource_monitor.get_remote_metrics_for_host(host_name)
        except Exception as e:
            data = {"ok": False, "error": str(e)}
        return jsonify(data)

    @flask_app.route('/monitor/target/<target_name>.json')
    @login_required
    def monitor_target_json(target_name: str):
        try:
            data = resource_monitor.get_remote_metrics_for_target(target_name)
        except Exception as e:
            data = {"ok": False, "error": str(e)}
        return jsonify(data)


    @flask_app.route('/monitor/series/<scope>/<name>.json')
    @login_required
    def monitor_series_json(scope: str, name: str):
        try:
            hours = int(request.args.get('hours', '24') or '24')
        except Exception:
            hours = 24
        
        try:
            series = rw_repo.get_metrics_series(scope, name, since_hours=hours, limit=1000)
            return jsonify({"ok": True, "items": series})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/server-status/<server_name>')
    @login_required
    def get_server_status_api(server_name: str):
        """API для получения реальных данных о состоянии сервера"""
        try:
            # Получаем SSH цель по имени
            ssh_target = rw_repo.get_ssh_target(server_name)
            if not ssh_target:
                return jsonify({"ok": False, "error": "Server not found"}), 404
            
            # Получаем реальные метрики сервера
            try:
                metrics = resource_monitor.get_remote_metrics_for_target(server_name)
                if metrics and metrics.get('ok'):
                    logger.debug(f"SSH connection successful for {server_name}")
                else:
                    logger.warning(f"SSH connection failed for {server_name}: {metrics.get('error', 'Unknown error')}")
                    return jsonify({
                        "ok": True,
                        "cpu": 0,
                        "ram_total": 0.0,
                        "ram_used": 0.0,
                        "ram_percent": 0,
                        "uptime": 0.0,
                        "load_1m": 0,
                        "load_5m": 0,
                        "load_15m": 0,
                        "disk_total": 0.0,
                        "disk_used": 0.0,
                        "disk_percent": 0,
                        "network_in": 0,
                        "network_out": 0,
                        "processes": 0,
                        "users": 0,
                        "status": "offline",
                        "last_check": datetime.now().strftime("%H:%M:%S")
                    })
                
                if metrics and metrics.get('ok'):
                    # Данные возвращаются напрямую, не в 'data' ключе
                    data = metrics
                    
                    # Извлекаем реальные данные
                    cpu_percent = data.get('cpu_percent', 0)
                    memory_total = data.get('memory_total_mb', 0) * 1024 * 1024  # Convert MB to bytes
                    memory_used = data.get('memory_used_mb', 0) * 1024 * 1024   # Convert MB to bytes
                    uptime_sec = data.get('uptime_sec', 0)
                    # Uptime в процентах от 24 часов (100% = 24 часа работы)
                    uptime_percent = min(100, (uptime_sec / (24 * 3600)) * 100) if uptime_sec else 0
                    load_average = data.get('loadavg', [0, 0, 0])
                    disk_data = data.get('disks', [])
                    disk_total = 0
                    disk_used = 0
                    if disk_data and len(disk_data) > 0:
                        first_disk = disk_data[0]
                        # Парсим размеры диска из строк (например, "20G", "500M")
                        size_str = first_disk.get('size', '0')
                        used_str = first_disk.get('used', '0')
                        disk_total = _parse_size_to_bytes(size_str)
                        disk_used = _parse_size_to_bytes(used_str)
                    network_in = data.get('network_recv', 0)
                    network_out = data.get('network_sent', 0)
                    processes = data.get('processes', 0)
                    users = data.get('users', 0)
                    
                    # Определяем статус сервера
                    status = 'online'
                    if cpu_percent > 90 or load_average[0] > 4:
                        status = 'warning'
                    elif cpu_percent == 0 and memory_used == 0:
                        status = 'offline'
                    
                    logger.debug(f"Processed data for {server_name}: cpu={cpu_percent}%, ram={memory_used/1024/1024/1024:.1f}GB/{memory_total/1024/1024/1024:.1f}GB, disk={disk_used/1024/1024/1024:.1f}GB/{disk_total/1024/1024/1024:.1f}GB, uptime={uptime_percent}%, status={status}")
                    
                    # Если CPU равен 0, но есть load average, рассчитываем CPU на основе load
                    if cpu_percent == 0 and load_average and len(load_average) > 0:
                        cpu_count = data.get('cpu_count', 1)
                        if cpu_count > 0:
                            cpu_percent = min(100, (load_average[0] / cpu_count) * 100)
                            logger.debug(f"Calculated CPU from load average for {server_name}: cpu={cpu_percent}% (load={load_average[0]}, cores={cpu_count})")
                    
                    # Сохраняем данные в БД
                    metrics_data = {
                        'cpu': round(cpu_percent, 1),
                        'ram_total': round(memory_total / 1024 / 1024 / 1024, 1),  # GB
                        'ram_used': round(memory_used / 1024 / 1024 / 1024, 1),   # GB
                        'ram_percent': round((memory_used / memory_total * 100) if memory_total > 0 else 0, 1),
                        'uptime': round(uptime_percent, 1),
                        'load_1m': round(load_average[0], 2),
                        'load_5m': round(load_average[1], 2),
                        'load_15m': round(load_average[2], 2),
                        'disk_total': round(disk_total / 1024 / 1024 / 1024, 1),  # GB
                        'disk_used': round(disk_used / 1024 / 1024 / 1024, 1),    # GB
                        'disk_percent': round((disk_used / disk_total * 100) if disk_total > 0 else 0, 1),
                        'network_in': round(network_in / 1024 / 1024, 2),  # MB
                        'network_out': round(network_out / 1024 / 1024, 2),  # MB
                        'processes': processes,
                        'users': users,
                        'status': status,
                        'last_check': datetime.now().strftime("%H:%M:%S")
                    }
                    
                    # Сохраняем в БД
                    try:
                        save_server_metrics(server_name, metrics_data)
                        logger.debug(f"Saved metrics for {server_name} to database")
                    except Exception as db_error:
                        logger.warning(f"Failed to save metrics for {server_name}: {db_error}")
                    
                    return jsonify({
                        "ok": True,
                        "cpu": metrics_data['cpu'],
                        "ram_total": metrics_data['ram_total'],
                        "ram_used": metrics_data['ram_used'],
                        "ram_percent": metrics_data['ram_percent'],
                        "uptime": metrics_data['uptime'],
                        "load_1m": metrics_data['load_1m'],
                        "load_5m": metrics_data['load_5m'],
                        "load_15m": metrics_data['load_15m'],
                        "disk_total": metrics_data['disk_total'],
                        "disk_used": metrics_data['disk_used'],
                        "disk_percent": metrics_data['disk_percent'],
                        "network_in": metrics_data['network_in'],
                        "network_out": metrics_data['network_out'],
                        "processes": metrics_data['processes'],
                        "users": metrics_data['users'],
                        "status": metrics_data['status'],
                        "last_check": metrics_data['last_check']
                    })
                else:
                    # Если не удалось получить данные, считаем сервер оффлайн
                    return jsonify({
                        "ok": True,
                        "cpu": 0,
                        "ram_total": 4.0,
                        "ram_used": 0.0,
                        "uptime": 0.0,
                        "status": "offline",
                        "last_check": datetime.now().strftime("%H:%M:%S")
                    })
                    
            except Exception as e:
                logger.warning(f"Could not get metrics for {server_name}: {e}")
                # Возвращаем оффлайн статус если не удалось получить данные
                return jsonify({
                    "ok": True,
                    "cpu": 0,
                    "ram_total": 4.0,
                    "ram_used": 0.0,
                    "uptime": 0.0,
                    "status": "offline",
                    "last_check": datetime.now().strftime("%H:%M:%S")
                })
                
        except Exception as e:
            logger.error(f"Error getting server status for {server_name}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/servers-status')
    @login_required
    def get_all_servers_status_api():
        """API для получения статуса всех серверов"""
        try:
            # Получаем все SSH цели
            ssh_targets = rw_repo.get_all_ssh_targets()
            servers_data = []
            
            for target in ssh_targets:
                try:
                    # Поддерживаем как dict, так и объект
                    name = None
                    if isinstance(target, dict):
                        name = target.get('target_name') or target.get('name')
                    else:
                        name = getattr(target, 'target_name', None) or getattr(target, 'name', None)
                    if not name:
                        raise ValueError('Invalid target record without name')

                    # Получаем метрики для каждого сервера
                    metrics = resource_monitor.get_remote_metrics_for_target(name)
                    
                    if metrics and metrics.get('ok'):
                        data = metrics.get('data', {})
                        
                        cpu_percent = data.get('cpu_percent', 0)
                        memory_total = data.get('memory_total', 0)
                        memory_used = data.get('memory_used', 0)
                        uptime_percent = data.get('uptime_percent', 0)
                        
                        # Определяем статус
                        status = 'online'
                        if cpu_percent > 90:
                            status = 'warning'
                        elif cpu_percent == 0 and memory_used == 0:
                            status = 'offline'
                        
                        servers_data.append({
                            "name": name,
                            "cpu": round(cpu_percent, 1),
                            "ram_total": round(memory_total / 1024 / 1024 / 1024, 1),
                            "ram_used": round(memory_used / 1024 / 1024 / 1024, 1),
                            "uptime": round(uptime_percent, 1),
                            "status": status,
                            "last_check": datetime.now().strftime("%H:%M:%S")
                        })
                    else:
                        # Сервер недоступен
                        servers_data.append({
                            "name": name,
                            "cpu": 0,
                            "ram_total": 4.0,
                            "ram_used": 0.0,
                            "uptime": 0.0,
                            "status": "offline",
                            "last_check": datetime.now().strftime("%H:%M:%S")
                        })
                        
                except Exception as e:
                    try:
                        tn = target.get('target_name') if isinstance(target, dict) else getattr(target, 'target_name', 'unknown')
                    except Exception:
                        tn = 'unknown'
                    logger.warning(f"Could not get metrics for {tn}: {e}")
                    servers_data.append({
                        "name": tn,
                        "cpu": 0,
                        "ram_total": 4.0,
                        "ram_used": 0.0,
                        "uptime": 0.0,
                        "status": "offline",
                        "last_check": datetime.now().strftime("%H:%M:%S")
                    })
            
            return jsonify({
                "ok": True,
                "servers": servers_data,
                "total": len(servers_data),
                "online": len([s for s in servers_data if s["status"] == "online"]),
                "warning": len([s for s in servers_data if s["status"] == "warning"]),
                "offline": len([s for s in servers_data if s["status"] == "offline"])
            })
            
        except Exception as e:
            logger.error(f"Error getting all servers status: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/notifications')
    @login_required
    def get_notifications_api():
        """API для получения уведомлений о новых пользователях и транзакциях"""
        try:
            notifications = []
            
            # Получаем новых пользователей за последние 24 часа
            recent_users = get_recent_users(hours=24)
            for user in recent_users:
                notifications.append({
                    "id": f"new-user-{user['telegram_id']}",
                    "type": "info",
                    "title": "Новый пользователь",
                    "text": f"@{user['username']} зарегистрировался",
                    "time": format_time_ago(user['registration_date']),
                    "unread": True
                })
            
            # Получаем новые транзакции за последние 24 часа
            recent_transactions = get_recent_transactions(hours=24)
            for transaction in recent_transactions:
                if transaction['status'] == 'completed':
                    notifications.append({
                        "id": f"transaction-{transaction['transaction_id']}",
                        "type": "success",
                        "title": "Новая транзакция",
                        "text": f"@{transaction['username']}: {transaction['amount_rub']}₽ ({transaction['payment_method']})",
                        "time": format_time_ago(transaction['created_date']),
                        "unread": True
                    })
            
            # Сортируем по времени (новые сначала)
            notifications.sort(key=lambda x: x['time'], reverse=True)
            
            return jsonify({
                "ok": True,
                "notifications": notifications[:10],  # Ограничиваем до 10 уведомлений
                "total": len(notifications)
            })
            
        except Exception as e:
            logger.error(f"Error getting notifications: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/server-metrics/<server_name>', methods=['GET'])
    @login_required
    def api_server_metrics(server_name):
        """API для получения метрик сервера из БД"""
        try:
            metrics = get_server_metrics(server_name)
            if metrics:
                return jsonify(metrics)
            else:
                return jsonify({"ok": False, "error": "Server not found"}), 404
        except Exception as e:
            logger.error(f"Error getting server metrics for {server_name}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/all-server-metrics', methods=['GET'])
    @login_required
    def api_all_server_metrics():
        """API для получения всех метрик серверов из БД"""
        try:
            metrics = get_server_metrics()
            if metrics:
                return jsonify({"ok": True, "servers": metrics})
            else:
                return jsonify({"ok": True, "servers": []})
        except Exception as e:
            logger.error(f"Error getting all server metrics: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/api/test-ssh/<server_name>', methods=['GET'])
    @login_required
    def test_ssh_connection(server_name: str):
        """API для тестирования SSH подключения"""
        try:
            # Получаем SSH цель по имени
            ssh_target = rw_repo.get_ssh_target(server_name)
            if not ssh_target:
                return jsonify({"ok": False, "error": "Server not found"}), 404
            
            logger.info(f"Testing SSH connection for {server_name}")
            logger.info(f"SSH target: {ssh_target}")
            
            # Получаем реальные метрики сервера
            metrics = resource_monitor.get_remote_metrics_for_target(server_name)
            logger.info(f"SSH test result for {server_name}: {metrics}")
            
            if metrics and metrics.get('ok'):
                return jsonify({
                    "ok": True,
                    "message": "SSH connection successful",
                    "raw_metrics": metrics
                })
            else:
                return jsonify({
                    "ok": False,
                    "error": metrics.get('error', 'Unknown SSH error'),
                    "raw_metrics": metrics
                })
                
        except Exception as e:
            logger.error(f"Error testing SSH for {server_name}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500


    @flask_app.route('/support/table.partial')
    @login_required
    def support_table_partial():
        status = request.args.get('status') or None
        page = request.args.get('page', 1, type=int)
        per_page = 12
        tickets, total = get_tickets_paginated(page=page, per_page=per_page, status=status)
        return render_template('partials/support_table.html', tickets=tickets)

    @flask_app.route('/support/open-count.partial')
    @login_required
    def support_open_count_partial():
        try:
            count = get_open_tickets_count() or 0
        except Exception:
            count = 0

        if count and count > 0:
            html = (
                '<span class="badge bg-green-lt" title="Открытые тикеты">'
                '<span class="status-dot status-dot-animated bg-green"></span>'
                f" {count}</span>"
            )
        else:
            html = ''
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}

    @flask_app.route('/users')
    @login_required
    def users_page():

        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 25, type=int)
        q = (request.args.get('q') or '').strip()


        users, total = get_users_paginated(page=page, per_page=per_page, q=q or None)
        user_ids = [u['telegram_id'] for u in users]


        try:
            keys_counts = get_keys_counts_for_users(user_ids)
            keys_status = get_users_keys_status(user_ids)
        except Exception:
            keys_counts = {}
            keys_status = {}

        for user in users:
            uid = user['telegram_id']

            try:
                user['balance'] = float(user.get('balance') or 0.0)
            except Exception:
                user['balance'] = 0.0
            user['keys_count'] = int(keys_counts.get(uid, 0) or 0)
            
            # Добавляем информацию о статусе ключей
            status_info = keys_status.get(uid, {})
            user['has_expired_keys'] = status_info.get('has_expired_keys', False)
            user['all_keys_expired'] = status_info.get('all_keys_expired', False)
            user['active_keys'] = status_info.get('active_keys', 0)


        from math import ceil
        total_pages = ceil(total / per_page) if per_page else 1

        common_data = get_common_template_data()
        return render_template('users.html', users=users, current_page=page, total_pages=total_pages, q=q, per_page=per_page, **common_data)


    @flask_app.route('/users/table.partial')
    @login_required
    def users_table_partial():
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 25, type=int)
        q = (request.args.get('q') or '').strip()
        users, total = get_users_paginated(page=page, per_page=per_page, q=q or None)
        user_ids = [u['telegram_id'] for u in users]
        try:
            keys_counts = get_keys_counts_for_users(user_ids)
            keys_status = get_users_keys_status(user_ids)
        except Exception:
            keys_counts = {}
            keys_status = {}
        for user in users:
            uid = user['telegram_id']
            try:
                user['balance'] = float(user.get('balance') or 0.0)
            except Exception:
                user['balance'] = 0.0
            user['keys_count'] = int(keys_counts.get(uid, 0) or 0)
            
            # Добавляем информацию о статусе ключей
            status_info = keys_status.get(uid, {})
            user['has_expired_keys'] = status_info.get('has_expired_keys', False)
            user['all_keys_expired'] = status_info.get('all_keys_expired', False)
            user['active_keys'] = status_info.get('active_keys', 0)
        return render_template('partials/users_table.html', users=users)


    @flask_app.route('/users/<int:user_id>/keys.partial')
    @login_required
    def user_keys_partial(user_id: int):
        try:
            keys = get_user_keys(user_id)
        except Exception:
            keys = []
        return render_template('partials/user_keys_table.html', keys=keys)


    @flask_app.route('/users/<int:user_id>/referrals.json')
    @login_required
    def user_referrals_json(user_id: int):
        try:
            refs = get_referrals_for_user(user_id) or []
            return jsonify({"ok": True, "items": refs, "count": len(refs)})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500


    @flask_app.route('/users/pagination.partial')
    @login_required
    def users_pagination_partial():
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 25, type=int)
        q = (request.args.get('q') or '').strip()
        _, total = get_users_paginated(page=page, per_page=per_page, q=q or None)
        from math import ceil
        total_pages = ceil(total / per_page) if per_page else 1
        return render_template('partials/users_pagination.html', current_page=page, total_pages=total_pages, q=q)

    @flask_app.route('/users/<int:user_id>/balance/adjust', methods=['POST'])
    @login_required
    def adjust_balance_route(user_id: int):
        try:
            delta = float(request.form.get('delta', '0') or '0')
        except ValueError:

            wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            if wants_json:
                return jsonify({"ok": False, "error": "invalid_amount"}), 400
            flash('Некорректная сумма изменения баланса.', 'danger')
            return redirect(url_for('users_page'))

        ok = adjust_user_balance(user_id, delta)
        message = 'Баланс изменён.' if ok else 'Не удалось изменить баланс.'
        category = 'success' if ok else 'danger'
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": ok, "message": message})
        flash(message, category)

        try:
            if ok:
                bot = _bot_controller.get_bot_instance()
                if bot:
                    sign = '+' if delta >= 0 else ''
                    text = f"💳 Ваш баланс был изменён администратором: {sign}{delta:.2f} RUB\nТекущий баланс: {get_balance(user_id):.2f} RUB"
                    loop = current_app.config.get('EVENT_LOOP')
                    if loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(bot.send_message(chat_id=user_id, text=text), loop)
                        logger.info(f"Запланирована отправка уведомления о балансе пользователю {user_id}")
                    else:

                        logger.warning("Цикл событий (EVENT_LOOP) не запущен; использую резервный asyncio.run для уведомления о балансе")
                        asyncio.run(bot.send_message(chat_id=user_id, text=text))
                else:
                    logger.warning("Экземпляр бота отсутствует; не могу отправить уведомление о балансе")
        except Exception as e:
            logger.warning(f"Не удалось отправить уведомление о балансе: {e}")
        return redirect(url_for('users_page'))

    @flask_app.route('/admin/keys')
    @login_required
    def admin_keys_page():
        keys = []
        try:
            keys = get_all_keys()
        except Exception:
            keys = []
        hosts = []
        try:
            hosts = get_all_hosts()
        except Exception:
            hosts = []
        users = []
        try:
            users = get_all_users()
        except Exception:
            users = []
        common_data = get_common_template_data()
        return render_template('admin_keys.html', keys=keys, hosts=hosts, users=users, **common_data)


    @flask_app.route('/admin/keys/table.partial')
    @login_required
    def admin_keys_table_partial():
        keys = []
        try:
            keys = get_all_keys()
        except Exception:
            keys = []
        return render_template('partials/admin_keys_table.html', keys=keys)

    @flask_app.route('/admin/hosts/<path:host_name>/plans')
    @login_required
    def admin_get_plans_for_host_json(host_name: str):
        try:
            plans = get_plans_for_host(host_name)
            data = [
                {
                    "plan_id": p.get('plan_id'),
                    "plan_name": p.get('plan_name'),
                    "months": p.get('months'),
                    "price": p.get('price'),
                } for p in plans
            ]
            return jsonify({"ok": True, "items": data})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/admin/keys/create', methods=['POST'])
    @login_required
    def create_key_route():
        try:
            user_id = int(request.form.get('user_id'))
            host_name = (request.form.get('host_name') or '').strip()
            Remnawave_uuid = (request.form.get('Remnawave_client_uuid') or '').strip()
            key_email = (request.form.get('key_email') or '').strip()
            expiry = request.form.get('expiry_date') or ''

            expiry_ms = int(datetime.fromisoformat(expiry).timestamp() * 1000) if expiry else 0
        except Exception:
            flash('Проверьте поля ключа.', 'danger')
            return redirect(request.referrer or url_for('admin_keys_page'))

        if not Remnawave_uuid:
            Remnawave_uuid = str(uuid.uuid4())

        result = None
        try:
            result = asyncio.run(remnawave_api.create_or_update_key_on_host(host_name, key_email, expiry_timestamp_ms=expiry_ms or None))
        except Exception as e:
            logger.error(f"Не удалось создать/обновить ключ на хосте: {e}")
            result = None
        if not result:
            flash('Не удалось создать ключ на хосте. Проверьте доступность Remnawave.', 'danger')
            return redirect(request.referrer or url_for('admin_keys_page'))


        try:
            Remnawave_uuid = result.get('client_uuid') or Remnawave_uuid
            expiry_ms = result.get('expiry_timestamp_ms') or expiry_ms
        except Exception:
            pass


        new_id = rw_repo.record_key_from_payload(
            user_id=user_id,
            payload=result,
            host_name=host_name,
        )
        flash(('Ключ добавлен.' if new_id else 'Ошибка при добавлении ключа.'), 'success' if new_id else 'danger')


        try:
            bot = _bot_controller.get_bot_instance()
            if bot and new_id:
                text = (
                    '🔐 Ваш ключ готов!\n'
                    f'Сервер: {host_name}\n'
                    'Выдан администратором через панель.\n'
                )
                if result and result.get('connection_string'):
                    cs = html_escape.escape(result['connection_string'])
                    text += f"\nПодключение:\n<pre><code>{cs}</code></pre>"
                loop = current_app.config.get('EVENT_LOOP')
                if loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(
                        bot.send_message(chat_id=user_id, text=text, parse_mode='HTML', disable_web_page_preview=True),
                        loop
                    )
                else:
                    asyncio.run(bot.send_message(chat_id=user_id, text=text, parse_mode='HTML', disable_web_page_preview=True))
        except Exception as e:
            logger.warning(f"Не удалось уведомить пользователя о новом ключе: {e}")
        return redirect(request.referrer or url_for('admin_keys_page'))

    @flask_app.route('/admin/keys/create-ajax', methods=['POST'])
    @login_required
    def create_key_ajax_route():
        """Создание ключа через панель: персонального либо универсального подарочного токена."""
        mode = (request.form.get('mode') or 'personal').strip()
        host_name = (request.form.get('host_name') or '').strip()
        if not host_name:
            return jsonify({"ok": False, "error": "host_required"}), 400

        comment = (request.form.get('comment') or '').strip()
        plan_id = request.form.get('plan_id')
        custom_days_raw = request.form.get('custom_days')
        expiry_str = (request.form.get('expiry_date') or '').strip()
        expiry_ms: int | None = None
        if expiry_str:
            try:
                expiry_dt = datetime.fromisoformat(expiry_str)
                expiry_ms = int(expiry_dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
            except Exception:
                return jsonify({"ok": False, "error": "invalid_expiry"}), 400

        days_total = 0
        if plan_id:
            plan = get_plan_by_id(plan_id)
            if plan:
                try:
                    months = int(plan.get('months') or 0)
                except Exception:
                    months = 0
                days_total += months * 30
        if custom_days_raw:
            try:
                days_total += max(0, int(custom_days_raw))
            except Exception:
                pass

        if mode == 'personal':
            try:
                user_id = int(request.form.get('user_id'))
                key_email = (request.form.get('key_email') or '').strip().lower()
            except Exception as e:
                logger.error(f"create_key_ajax_route: неверные параметры персонального режима: {e}")
                return jsonify({"ok": False, "error": "bad_request"}), 400
            if not key_email:
                return jsonify({"ok": False, "error": "email_required"}), 400
            target_user = get_user(user_id)
            if not target_user:
                return jsonify({"ok": False, "error": "user_not_found"}), 404

            if expiry_ms is None and days_total > 0:
                expiry_ms = int((datetime.utcnow() + timedelta(days=days_total)).replace(tzinfo=timezone.utc).timestamp() * 1000)

            try:
                result = asyncio.run(remnawave_api.create_or_update_key_on_host(
                    host_name,
                    key_email,
                    expiry_timestamp_ms=expiry_ms or None,
                ))
            except Exception as e:
                result = None
                logger.error(f"create_key_ajax_route: ошибка панели/хоста: {e}")
            if not result:
                return jsonify({"ok": False, "error": "host_failed"}), 500

            key_id = rw_repo.record_key_from_payload(
                user_id=user_id,
                payload=result,
                host_name=host_name,
                description=comment,
            )
            if not key_id:
                return jsonify({"ok": False, "error": "db_failed"}), 500


            try:
                bot = _bot_controller.get_bot_instance()
                if bot and key_id:
                    text = (
                        '🔐 Ваш ключ готов!\n'
                        f'Сервер: {host_name}\n'
                        'Выдан администратором через панель.\n'
                    )
                    if result and result.get('connection_string'):
                        cs = html_escape.escape(result['connection_string'])
                        text += f"\nПодключение:\n<pre><code>{cs}</code></pre>"
                    loop = current_app.config.get('EVENT_LOOP')
                    if loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(
                            bot.send_message(chat_id=user_id, text=text, parse_mode='HTML', disable_web_page_preview=True),
                            loop
                        )
                    else:
                        asyncio.run(bot.send_message(chat_id=user_id, text=text, parse_mode='HTML', disable_web_page_preview=True))
            except Exception as e:
                logger.warning(f"Не удалось уведомить пользователя (ajax): {e}")

            return jsonify({
                "ok": True,
                "key_id": key_id,
                "uuid": result.get('client_uuid'),
                "expiry_ms": result.get('expiry_timestamp_ms'),
                "connection": result.get('connection_string')
            })

        if mode == 'gift':


            expiry_ms: int | None = None
            if expiry_str:
                try:
                    expiry_dt = datetime.fromisoformat(expiry_str)
                    expiry_ms = int(expiry_dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
                except Exception:
                    return jsonify({"ok": False, "error": "invalid_expiry"}), 400
            if expiry_ms is None and days_total > 0:
                expiry_ms = int((datetime.utcnow() + timedelta(days=days_total)).replace(tzinfo=timezone.utc).timestamp() * 1000)


            base_local = f"gift-{uuid.uuid4().hex[:8]}"
            domain = "bot.local"
            attempt = 0
            while True:
                candidate_email = f"{base_local if attempt == 0 else base_local + '-' + str(attempt)}@{domain}"
                if not rw_repo.get_key_by_email(candidate_email):
                    break
                attempt += 1


            try:
                result = asyncio.run(remnawave_api.create_or_update_key_on_host(
                    host_name,
                    candidate_email,
                    expiry_timestamp_ms=expiry_ms or None,
                    description=comment or 'Gift key (created via admin panel)',
                    tag='GIFT',
                ))
            except Exception as e:
                logger.error(f"Создание подарочного ключа: ошибка remnawave: {e}")
                result = None
            if not result:
                return jsonify({"ok": False, "error": "host_failed"}), 500


            key_id = rw_repo.record_key_from_payload(
                user_id=0,
                payload=result,
                host_name=host_name,
                description=comment or 'Gift key',
            )
            if not key_id:
                return jsonify({"ok": False, "error": "db_failed"}), 500


            return jsonify({
                "ok": True,
                "key_id": key_id,
                "email": candidate_email,
                "uuid": result.get('client_uuid'),
                "expiry_ms": result.get('expiry_timestamp_ms') or expiry_ms,
                "connection": result.get('connection_string'),
                "note": "Gift key created (not bound to Telegram user)."
            })

        return jsonify({"ok": False, "error": "unsupported_mode"}), 400

    @flask_app.route('/admin/keys/generate-email')
    @login_required
    def generate_key_email_route():
        try:
            user_id = int(request.args.get('user_id'))
        except Exception:
            return jsonify({"ok": False, "error": "invalid user_id"}), 400
        try:
            user = get_user(user_id) or {}
            raw_username = (user.get('username') or f'user{user_id}').lower()
            import re
            username_slug = re.sub(r"[^a-z0-9._-]", "_", raw_username).strip("_")[:16]
            # Ensure we have a valid username slug
            if not username_slug or not re.match(r"^[a-z0-9]", username_slug):
                username_slug = f"user{user_id}"
            base_local = f"{username_slug}"
            candidate_local = base_local
            attempt = 1
            while True:
                candidate_email = f"{candidate_local}@bot.local"
                if not rw_repo.get_key_by_email(candidate_email):
                    break
                attempt += 1
                candidate_local = f"{base_local}-{attempt}"
            return jsonify({"ok": True, "email": candidate_email})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/admin/keys/<int:key_id>/delete', methods=['POST'])
    @login_required
    def delete_key_route(key_id: int):

        try:
            key = rw_repo.get_key_by_id(key_id)
            if key:
                try:
                    asyncio.run(remnawave_api.delete_client_on_host(key['host_name'], key['key_email']))
                except Exception:
                    pass
        except Exception:
            pass
        ok = delete_key_by_id(key_id)
        flash('Ключ удалён.' if ok else 'Не удалось удалить ключ.', 'success' if ok else 'danger')
        return redirect(request.referrer or url_for('admin_keys_page'))

    @flask_app.route('/admin/keys/<int:key_id>/adjust-expiry', methods=['POST'])
    @login_required
    def adjust_key_expiry_route(key_id: int):
        try:
            delta_days = int(request.form.get('delta_days', '0'))
        except Exception:
            return jsonify({"ok": False, "error": "invalid_delta"}), 400
        key = rw_repo.get_key_by_id(key_id)
        if not key:
            return jsonify({"ok": False, "error": "not_found"}), 404
        try:

            cur_expiry = key.get('expiry_date')
            if isinstance(cur_expiry, str):
                try:
                    exp_dt = datetime.fromisoformat(cur_expiry)
                except Exception:

                    try:
                        exp_dt = datetime.strptime(cur_expiry, '%Y-%m-%d %H:%M:%S')
                    except Exception:
                        exp_dt = datetime.utcnow()
            else:
                exp_dt = cur_expiry or datetime.utcnow()
            new_dt = exp_dt + timedelta(days=delta_days)
            new_ms = int(new_dt.timestamp() * 1000)


            try:
                result = asyncio.run(remnawave_api.create_or_update_key_on_host(
                    host_name=key.get('host_name'),
                    email=key.get('key_email'),
                    expiry_timestamp_ms=new_ms
                ))
            except Exception as e:
                result = None
            if not result or not result.get('expiry_timestamp_ms'):
                return jsonify({"ok": False, "error": "remnawave_update_failed"}), 500


            client_uuid = result.get('client_uuid') or key.get('remnawave_user_uuid') or ''
            if not rw_repo.update_key(
                key_id,
                remnawave_user_uuid=client_uuid,
                expire_at_ms=int(result.get('expiry_timestamp_ms') or new_ms),
                subscription_url=result.get('subscription_url') or result.get('connection_string'),
            ):
                return jsonify({"ok": False, "error": "db_update_failed"}), 500


            try:
                user_id = key.get('user_id')
                new_ms_final = int(result.get('expiry_timestamp_ms'))
                new_dt_local = datetime.fromtimestamp(new_ms_final/1000)
                text = (
                    "🗓️ Срок вашего VPN-ключа изменён администратором.\n"
                    f"Хост: {key.get('host_name')}\n"
                    f"Email ключа: {key.get('key_email')}\n"
                    f"Новая дата истечения: {new_dt_local.strftime('%Y-%m-%d %H:%M')}"
                )
                if user_id:
                    bot = _bot_controller.get_bot_instance()
                    loop = current_app.config.get('EVENT_LOOP')
                    if bot and loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(bot.send_message(chat_id=user_id, text=text), loop)
                    elif bot:
                        asyncio.run(bot.send_message(chat_id=user_id, text=text))
            except Exception:
                pass

            return jsonify({"ok": True, "new_expiry_ms": int(result.get('expiry_timestamp_ms'))})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @flask_app.route('/admin/keys/sweep-expired', methods=['POST'])
    @login_required
    def sweep_expired_keys_route():
        removed = 0
        failed = 0
        now = datetime.utcnow()
        keys = get_all_keys()
        for k in keys:
            exp = k.get('expiry_date')
            exp_dt = None
            try:
                if isinstance(exp, str):
                    s = exp.strip()
                    if s:
                        try:

                            exp_dt = datetime.fromisoformat(s)
                        except Exception:
                            try:
                                exp_dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
                            except Exception:

                                try:
                                    exp_dt = datetime.strptime(s, '%Y-%m-%d %H:%M:%S')
                                except Exception:
                                    exp_dt = None
                else:
                    exp_dt = exp
            except Exception:
                exp_dt = None

            try:
                if exp_dt is not None and getattr(exp_dt, 'tzinfo', None) is not None:
                    exp_dt = exp_dt.astimezone(timezone.utc).replace(tzinfo=None)
            except Exception:
                pass
            if not exp_dt or exp_dt > now:
                continue

            try:
                try:

                    host_for_delete = (k.get('host_name') or '').strip()
                    if not host_for_delete:
                        try:
                            sq = (k.get('squad_uuid') or k.get('squadUuid') or '').strip()
                            if sq:
                                squad = rw_repo.get_squad(sq)
                                if squad and squad.get('host_name'):
                                    host_for_delete = squad.get('host_name')
                        except Exception:
                            pass
                    if host_for_delete:
                        asyncio.run(remnawave_api.delete_client_on_host(host_for_delete, k.get('key_email')))
                except Exception:
                    pass
                delete_key_by_id(k.get('key_id'))
                removed += 1

                try:
                    bot = _bot_controller.get_bot_instance()
                    loop = current_app.config.get('EVENT_LOOP')
                    text = (
                        "Ваш ключ был автоматически удалён по истечении срока.\n"
                        f"Хост: {k.get('host_name')}\nEmail: {k.get('key_email')}\n"
                        "При необходимости вы можете оформить новый ключ."
                    )
                    if bot and loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(bot.send_message(chat_id=k.get('user_id'), text=text), loop)
                    else:
                        asyncio.run(bot.send_message(chat_id=k.get('user_id'), text=text))
                except Exception:
                    pass
            except Exception:
                failed += 1
        flash(f"Удалено истёкших ключей: {removed}. Ошибок: {failed}.", 'success' if failed == 0 else 'warning')
        return redirect(request.referrer or url_for('admin_keys_page'))

    @flask_app.route('/admin/keys/<int:key_id>/comment', methods=['POST'])
    @login_required
    def update_key_comment_route(key_id: int):
        comment = (request.form.get('comment') or '').strip()
        ok = update_key_comment(key_id, comment)
        flash('Комментарий обновлён.' if ok else 'Не удалось обновить комментарий.', 'success' if ok else 'danger')
        return redirect(request.referrer or url_for('admin_keys_page'))


    @flask_app.route('/admin/hosts/ssh/update', methods=['POST'])
    @login_required
    def update_host_ssh_route():
        host_name = (request.form.get('host_name') or '').strip()
        ssh_host = (request.form.get('ssh_host') or '').strip() or None
        ssh_port_raw = (request.form.get('ssh_port') or '').strip()
        ssh_user = (request.form.get('ssh_user') or '').strip() or None
        ssh_password = request.form.get('ssh_password')
        ssh_key_path = (request.form.get('ssh_key_path') or '').strip() or None
        ssh_port = None
        try:
            ssh_port = int(ssh_port_raw) if ssh_port_raw else None
        except Exception:
            ssh_port = None
        ok = update_host_ssh_settings(host_name, ssh_host=ssh_host, ssh_port=ssh_port, ssh_user=ssh_user,
                                      ssh_password=ssh_password, ssh_key_path=ssh_key_path)
        flash('SSH-параметры обновлены.' if ok else 'Не удалось обновить SSH-параметры.', 'success' if ok else 'danger')
        return redirect(request.referrer or url_for('settings_page'))


    @flask_app.route('/admin/ssh-targets/<target_name>/speedtest/run', methods=['POST'])
    @login_required
    def run_ssh_target_speedtest_route(target_name: str):
        logger.info(f"Панель: запущен спидтест для SSH-цели '{target_name}'")
        try:
            res = asyncio.run(speedtest_runner.run_and_store_ssh_speedtest_for_target(target_name))
        except Exception as e:
            res = {"ok": False, "error": str(e)}
        if res and res.get('ok'):
            logger.info(f"Панель: спидтест для SSH-цели '{target_name}' завершён успешно")
        else:
            logger.warning(f"Панель: спидтест для SSH-цели '{target_name}' завершился с ошибкой: {res.get('error') if res else 'unknown'}")
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify(res)
        flash(('Тест выполнен.' if res and res.get('ok') else f"Ошибка теста: {res.get('error') if res else 'unknown'}"), 'success' if res and res.get('ok') else 'danger')
        return redirect(request.referrer or url_for('settings_page', tab='hosts'))


    @flask_app.route('/admin/ssh-targets/speedtests/run-all', methods=['POST'])
    @login_required
    def run_all_ssh_target_speedtests_route():
        logger.info("Панель: запуск спидтеста ДЛЯ ВСЕХ SSH-целей")
        try:
            targets = get_all_ssh_targets()
        except Exception:
            targets = []
        errors = []
        ok_count = 0
        total = 0
        for t in targets or []:
            name = (t.get('target_name') or '').strip()
            if not name:
                continue
            total += 1
            try:
                res = asyncio.run(speedtest_runner.run_and_store_ssh_speedtest_for_target(name))
                if res and res.get('ok'):
                    ok_count += 1
                else:
                    errors.append(f"{name}: {res.get('error') if res else 'unknown'}")
            except Exception as e:
                errors.append(f"{name}: {e}")
        logger.info(f"Панель: завершён спидтест ДЛЯ ВСЕХ SSH-целей: ок={ok_count}, всего={total}")
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": len(errors) == 0, "done": ok_count, "total": total, "errors": errors})
        if errors:
            flash(f"SSH цели: выполнено {ok_count}/{total}. Ошибки: {'; '.join(errors[:3])}{'…' if len(errors) > 3 else ''}", 'warning')
        else:
            flash(f"SSH цели: тесты скорости выполнены для всех ({ok_count}/{total})", 'success')
        return redirect(request.referrer or url_for('dashboard_page'))


    @flask_app.route('/admin/hosts/<path:host_name>/speedtest/run', methods=['POST'])
    @login_required
    def run_host_speedtest_route(host_name: str):
        method = (request.form.get('method') or '').strip().lower()
        logger.info(f"Панель: запущен спидтест для хоста '{host_name}', метод='{method or 'both'}'")
        try:
            if method == 'ssh':
                res = asyncio.run(speedtest_runner.run_and_store_ssh_speedtest(host_name))
            elif method == 'net':
                res = asyncio.run(speedtest_runner.run_and_store_net_probe(host_name))
            else:

                res = asyncio.run(speedtest_runner.run_both_for_host(host_name))
        except Exception as e:
            res = {'ok': False, 'error': str(e)}
        if res and res.get('ok'):
            logger.info(f"Панель: спидтест для хоста '{host_name}' завершён успешно")
        else:
            logger.warning(f"Панель: спидтест для хоста '{host_name}' завершился с ошибкой: {res.get('error') if res else 'unknown'}")
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify(res)
        flash(('Тест выполнен.' if res and res.get('ok') else f"Ошибка теста: {res.get('error') if res else 'unknown'}"), 'success' if res and res.get('ok') else 'danger')
        return redirect(request.referrer or url_for('settings_page'))

    @flask_app.route('/admin/hosts/<path:host_name>/speedtests.json')
    @login_required
    def host_speedtests_json(host_name: str):
        try:
            limit = int(request.args.get('limit') or 20)
        except Exception:
            limit = 20
        try:
            items = get_speedtests(host_name, limit=limit) or []
            return jsonify({
                'ok': True,
                'items': items
            })
        except Exception as e:
            return jsonify({'ok': False, 'error': str(e)}), 500

    @flask_app.route('/admin/speedtests/run-all', methods=['POST'])
    @login_required
    def run_all_speedtests_route():

        logger.info("Панель: запуск спидтеста ДЛЯ ВСЕХ хостов")
        try:
            hosts = get_all_hosts()
        except Exception:
            hosts = []
        errors = []
        ok_count = 0
        for h in hosts:
            name = h.get('host_name')
            if not name:
                continue
            try:
                res = asyncio.run(speedtest_runner.run_both_for_host(name))
                if res and res.get('ok'):
                    ok_count += 1
                else:
                    errors.append(f"{name}: {res.get('error') if res else 'unknown'}")
            except Exception as e:
                errors.append(f"{name}: {e}")
        logger.info(f"Панель: завершён спидтест ДЛЯ ВСЕХ хостов: ок={ok_count}, всего={len(hosts)}")

        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": len(errors) == 0, "done": ok_count, "total": len(hosts), "errors": errors})
        if errors:
            flash(f"Выполнено для {ok_count}/{len(hosts)}. Ошибки: {'; '.join(errors[:3])}{'…' if len(errors) > 3 else ''}", 'warning')
        else:
            flash(f"Тесты скорости выполнены для всех хостов: {ok_count}/{len(hosts)}", 'success')
        return redirect(request.referrer or url_for('dashboard_page'))


    @flask_app.route('/admin/hosts/<path:host_name>/speedtest/install', methods=['POST'])
    @login_required
    def auto_install_speedtest_route(host_name: str):

        try:
            res = asyncio.run(speedtest_runner.auto_install_speedtest_on_host(host_name))
        except Exception as e:
            res = {'ok': False, 'log': str(e)}
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": bool(res.get('ok')), "log": res.get('log')})
        flash(('Установка завершена успешно.' if res.get('ok') else 'Не удалось установить speedtest на хост.') , 'success' if res.get('ok') else 'danger')

        try:
            log = res.get('log') or ''
            short = '\n'.join((log.splitlines() or [])[-20:])
            if short:
                flash(short, 'secondary')
        except Exception:
            pass
        return redirect(request.referrer or url_for('settings_page'))

    @flask_app.route('/admin/balance')
    @login_required
    def admin_balance_page():
        try:
            user_id = request.args.get('user_id', type=int)
        except Exception:
            user_id = None
        user = None
        balance = None
        referrals = []
        if user_id:
            try:
                user = get_user(user_id)
                balance = get_balance(user_id)
                referrals = get_referrals_for_user(user_id)
            except Exception:
                pass
        common_data = get_common_template_data()
        return render_template('admin_balance.html', user=user, balance=balance, referrals=referrals, **common_data)

    @flask_app.route('/support')
    @login_required
    def support_list_page():
        status = request.args.get('status')
        page = request.args.get('page', 1, type=int)
        per_page = 12
        tickets, total = get_tickets_paginated(page=page, per_page=per_page, status=status if status in ['open', 'closed'] else None)
        total_pages = ceil(total / per_page) if per_page else 1
        open_count = get_open_tickets_count()
        closed_count = get_closed_tickets_count()
        all_count = get_all_tickets_count()
        common_data = get_common_template_data()
        return render_template(
            'support.html',
            tickets=tickets,
            current_page=page,
            total_pages=total_pages,
            filter_status=status,
            open_count=open_count,
            closed_count=closed_count,
            all_count=all_count,
            **common_data
        )

    @flask_app.route('/support/<int:ticket_id>', methods=['GET', 'POST'])
    @login_required
    def support_ticket_page(ticket_id):
        ticket = get_ticket(ticket_id)
        if not ticket:
            flash('Тикет не найден.', 'danger')
            return redirect(url_for('support_list_page'))

        if request.method == 'POST':
            message = (request.form.get('message') or '').strip()
            action = request.form.get('action')
            if action == 'reply':
                if not message:
                    flash('Сообщение не может быть пустым.', 'warning')
                else:
                    add_support_message(ticket_id, sender='admin', content=message)
                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        user_chat_id = ticket.get('user_id')
                        if bot and loop and loop.is_running() and user_chat_id:
                            text = f"Ответ по тикету #{ticket_id}:\n\n{message}"
                            asyncio.run_coroutine_threadsafe(bot.send_message(user_chat_id, text), loop)
                        else:
                            logger.error("Ответ поддержки: support-бот или цикл событий недоступны; сообщение пользователю не отправлено.")
                    except Exception as e:
                        logger.error(f"Ответ поддержки: не удалось отправить сообщение пользователю {ticket.get('user_id')} через support-бота: {e}", exc_info=True)
                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        forum_chat_id = ticket.get('forum_chat_id')
                        thread_id = ticket.get('message_thread_id')
                        if bot and loop and loop.is_running() and forum_chat_id and thread_id:
                            text = f"💬 Ответ админа из панели по тикету #{ticket_id}:\n\n{message}"
                            asyncio.run_coroutine_threadsafe(
                                bot.send_message(chat_id=int(forum_chat_id), text=text, message_thread_id=int(thread_id)),
                                loop
                            )
                    except Exception as e:
                        logger.warning(f"Ответ поддержки: не удалось отзеркалить сообщение в тему форума для тикета {ticket_id}: {e}")
                    flash('Ответ отправлен.', 'success')
                return redirect(url_for('support_ticket_page', ticket_id=ticket_id))
            elif action == 'close':
                if ticket.get('status') != 'closed' and set_ticket_status(ticket_id, 'closed'):
                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        forum_chat_id = ticket.get('forum_chat_id')
                        thread_id = ticket.get('message_thread_id')
                        if bot and loop and loop.is_running() and forum_chat_id and thread_id:
                            asyncio.run_coroutine_threadsafe(
                                bot.close_forum_topic(chat_id=int(forum_chat_id), message_thread_id=int(thread_id)),
                                loop
                            )
                    except Exception as e:
                        logger.warning(f"Закрытие тикета: не удалось закрыть тему форума для тикета {ticket_id}: {e}")
                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        user_chat_id = ticket.get('user_id')
                        if bot and loop and loop.is_running() and user_chat_id:
                            text = f"✅ Ваш тикет #{ticket_id} был закрыт администратором. Вы можете создать новое обращение при необходимости."
                            asyncio.run_coroutine_threadsafe(bot.send_message(int(user_chat_id), text), loop)
                    except Exception as e:
                        logger.warning(f"Закрытие тикета: не удалось уведомить пользователя {ticket.get('user_id')} о закрытии тикета #{ticket_id}: {e}")
                    flash('Тикет закрыт.', 'success')
                else:
                    flash('Не удалось закрыть тикет.', 'danger')
                return redirect(url_for('support_ticket_page', ticket_id=ticket_id))
            elif action == 'open':
                if ticket.get('status') != 'open' and set_ticket_status(ticket_id, 'open'):
                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        forum_chat_id = ticket.get('forum_chat_id')
                        thread_id = ticket.get('message_thread_id')
                        if bot and loop and loop.is_running() and forum_chat_id and thread_id:
                            asyncio.run_coroutine_threadsafe(
                                bot.reopen_forum_topic(chat_id=int(forum_chat_id), message_thread_id=int(thread_id)),
                                loop
                            )
                    except Exception as e:
                        logger.warning(f"Открытие тикета: не удалось переоткрыть тему форума для тикета {ticket_id}: {e}")

                    try:
                        bot = _support_bot_controller.get_bot_instance()
                        loop = current_app.config.get('EVENT_LOOP')
                        user_chat_id = ticket.get('user_id')
                        if bot and loop and loop.is_running() and user_chat_id:
                            text = f"🔓 Ваш тикет #{ticket_id} снова открыт. Вы можете продолжить переписку."
                            asyncio.run_coroutine_threadsafe(bot.send_message(int(user_chat_id), text), loop)
                    except Exception as e:
                        logger.warning(f"Открытие тикета: не удалось уведомить пользователя {ticket.get('user_id')} об открытии тикета #{ticket_id}: {e}")
                    flash('Тикет открыт.', 'success')
                else:
                    flash('Не удалось открыть тикет.', 'danger')
                return redirect(url_for('support_ticket_page', ticket_id=ticket_id))

        messages = get_ticket_messages(ticket_id)
        common_data = get_common_template_data()
        return render_template('ticket.html', ticket=ticket, messages=messages, **common_data)

    @flask_app.route('/support/<int:ticket_id>/messages.json')
    @login_required
    def support_ticket_messages_api(ticket_id):
        ticket = get_ticket(ticket_id)
        if not ticket:
            return jsonify({"error": "not_found"}), 404
        messages = get_ticket_messages(ticket_id) or []
        items = [
            {
                "sender": m.get('sender'),
                "content": m.get('content'),
                "created_at": m.get('created_at')
            }
            for m in messages
        ]
        return jsonify({
            "ticket_id": ticket_id,
            "status": ticket.get('status'),
            "messages": items
        })

    @flask_app.route('/support/<int:ticket_id>/delete', methods=['POST'])
    @login_required
    def delete_support_ticket_route(ticket_id: int):
        ticket = get_ticket(ticket_id)
        if not ticket:
            flash('Тикет не найден.', 'danger')
            return redirect(url_for('support_list_page'))
        try:
            bot = _support_bot_controller.get_bot_instance()
            loop = current_app.config.get('EVENT_LOOP')
            forum_chat_id = ticket.get('forum_chat_id')
            thread_id = ticket.get('message_thread_id')
            if bot and loop and loop.is_running() and forum_chat_id and thread_id:
                try:
                    fut = asyncio.run_coroutine_threadsafe(
                        bot.delete_forum_topic(chat_id=int(forum_chat_id), message_thread_id=int(thread_id)),
                        loop
                    )
                    fut.result(timeout=5)
                except Exception as e:
                    logger.warning(f"Удаление темы форума не удалось для тикета {ticket_id} (чат {forum_chat_id}, тема {thread_id}): {e}. Пытаюсь закрыть тему как фолбэк.")
                    try:
                        fut2 = asyncio.run_coroutine_threadsafe(
                            bot.close_forum_topic(chat_id=int(forum_chat_id), message_thread_id=int(thread_id)),
                            loop
                        )
                        fut2.result(timeout=5)
                    except Exception as e2:
                        logger.warning(f"Фолбэк-закрытие темы форума также не удалось для тикета {ticket_id}: {e2}")
            else:
                logger.error("Удаление тикета: support-бот или цикл событий недоступны, либо отсутствуют forum_chat_id/message_thread_id; тема не удалена.")
        except Exception as e:
            logger.warning(f"Не удалось обработать удаление темы форума для тикета {ticket_id} перед удалением: {e}")
        if delete_ticket(ticket_id):
            flash(f"Тикет #{ticket_id} удалён.", 'success')
            return redirect(request.referrer or url_for('support_list_page'))
        else:
            flash(f"Не удалось удалить тикет #{ticket_id}.", 'danger')
            return redirect(url_for('support_ticket_page', ticket_id=ticket_id))


    @flask_app.route('/settings', methods=['GET', 'POST'])
    @login_required
    def settings_page():
        if request.method == 'POST':
            logger.info(f"Settings POST received. Total form keys: {len(request.form.keys())}")
            
            # Log all referral-related fields
            referral_fields = ['enable_referrals', 'referral_reward_type', 'minimum_withdrawal', 
                             'referral_percentage', 'fixed_referral_bonus_amount', 
                             'referral_on_start_referrer_amount', 'referral_discount']
            logger.info("=== Referral fields in request ===")
            for field in referral_fields:
                value = request.form.get(field)
                logger.info(f"  {field}: {value}")
            logger.info("==================================")

            if 'panel_password' in request.form and request.form.get('panel_password'):
                update_setting('panel_password', request.form.get('panel_password'))


            checkbox_keys = ['force_subscription', 'sbp_enabled', 'trial_enabled', 'enable_referrals', 'enable_fixed_referral_bonus', 'stars_enabled', 'yoomoney_enabled', 'monitoring_enabled', 'notification_sound_enabled']
            for checkbox_key in checkbox_keys:
                values = request.form.getlist(checkbox_key)
                value = values[-1] if values else 'false'
                logger.info(f"Checkbox {checkbox_key} = {value}")
                update_setting(checkbox_key, value)


            for key in ALL_SETTINGS_KEYS:
                if key in checkbox_keys or key == 'panel_password':
                    continue
                if key in request.form:
                    value = request.form.get(key)
                    if any(ref in key for ref in ['referral', 'withdrawal']):
                        logger.info(f"Updating referral setting {key} = {value}")
                    update_setting(key, value)

            # Check if it's an AJAX request
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': True, 'message': 'Настройки успешно сохранены!'})
            
            flash('Настройки сохранены.', 'success')
            next_hash = (request.form.get('next_hash') or '').strip() or '#panel'
            next_tab = (next_hash[1:] if next_hash.startswith('#') else next_hash) or 'panel'
            return redirect(url_for('settings_page', tab=next_tab))

        current_settings = get_all_settings()
        hosts = get_all_hosts()
        for host in hosts:
            host['plans'] = get_plans_for_host(host['host_name'])

            try:
                host['latest_speedtest'] = get_latest_speedtest(host['host_name'])
            except Exception:
                host['latest_speedtest'] = None

        try:
            ssh_targets = get_all_ssh_targets()
        except Exception:
            ssh_targets = []
        

        backups = []
        try:
            from pathlib import Path
            bdir = backup_manager.BACKUPS_DIR
            for p in sorted(bdir.glob('db-backup-*.zip'), key=lambda x: x.stat().st_mtime, reverse=True):
                try:
                    st = p.stat()
                    backups.append({
                        'name': p.name,
                        # Human friendly
                        'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M'),
                        # Epoch seconds for reliable parsing on client
                        'mtime_ts': int(st.st_mtime),
                        'size': st.st_size
                    })
                except Exception:
                    pass
        except Exception:
            backups = []

        common_data = get_common_template_data()
        return render_template('settings.html', settings=current_settings, hosts=hosts, ssh_targets=ssh_targets, backups=backups, **common_data)


    @flask_app.route('/admin/ssh-targets/create', methods=['POST'])
    @login_required
    def create_ssh_target_route():
        name = (request.form.get('target_name') or '').strip()
        ssh_host = (request.form.get('ssh_host') or '').strip()
        ssh_port = request.form.get('ssh_port')
        ssh_user = (request.form.get('ssh_user') or '').strip() or None
        ssh_password = request.form.get('ssh_password')
        ssh_key_path = (request.form.get('ssh_key_path') or '').strip() or None
        description = (request.form.get('description') or '').strip() or None
        try:
            ssh_port_val = int(ssh_port) if ssh_port else 22
        except Exception:
            ssh_port_val = 22
        if not name or not ssh_host:
            flash('Укажите имя цели и SSH хост.', 'warning')
            return redirect(url_for('settings_page', tab='hosts'))
        ok = create_ssh_target(
            target_name=name,
            ssh_host=ssh_host,
            ssh_port=ssh_port_val,
            ssh_user=ssh_user,
            ssh_password=ssh_password,
            ssh_key_path=ssh_key_path,
            description=description,
        )
        flash('SSH-цель добавлена.' if ok else 'Не удалось добавить SSH-цель.', 'success' if ok else 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/admin/ssh-targets/<target_name>/update', methods=['POST'])
    @login_required
    def update_ssh_target_route(target_name: str):
        ssh_host = (request.form.get('ssh_host') or '').strip() if 'ssh_host' in request.form else None
        ssh_port_raw = (request.form.get('ssh_port') or '').strip() if 'ssh_port' in request.form else None
        ssh_user = (request.form.get('ssh_user') or '').strip() if 'ssh_user' in request.form else None
        ssh_password = request.form.get('ssh_password') if 'ssh_password' in request.form else None
        ssh_key_path = (request.form.get('ssh_key_path') or '').strip() if 'ssh_key_path' in request.form else None
        description = (request.form.get('description') or '').strip() if 'description' in request.form else None
        try:
            ssh_port = int(ssh_port_raw) if ssh_port_raw else None
        except Exception:
            ssh_port = None
        ok = update_ssh_target_fields(
            target_name,
            ssh_host=ssh_host,
            ssh_port=ssh_port,
            ssh_user=ssh_user,
            ssh_password=ssh_password,
            ssh_key_path=ssh_key_path,
            description=description,
        )
        flash('SSH-цель обновлена.' if ok else 'Не удалось обновить SSH-цель.', 'success' if ok else 'danger')
        return redirect(request.referrer or url_for('settings_page', tab='hosts'))

    @flask_app.route('/admin/ssh-targets/<target_name>/delete', methods=['POST'])
    @login_required
    def delete_ssh_target_route(target_name: str):
        ok = delete_ssh_target(target_name)
        flash('SSH-цель удалена.' if ok else 'Не удалось удалить SSH-цель.', 'success' if ok else 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    

    @flask_app.route('/admin/ssh-targets/<target_name>/speedtest/install', methods=['POST'])
    @login_required
    def auto_install_speedtest_on_target_route(target_name: str):
        try:
            res = asyncio.run(speedtest_runner.auto_install_speedtest_on_target(target_name))
        except Exception as e:
            res = {'ok': False, 'log': str(e)}
        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": bool(res.get('ok')), "log": res.get('log')})
        flash(('Установка завершена успешно.' if res.get('ok') else 'Не удалось установить speedtest на цель.') , 'success' if res.get('ok') else 'danger')
        try:
            log = res.get('log') or ''
            short = '\n'.join((log.splitlines() or [])[-20:])
            if short:
                flash(short, 'secondary')
        except Exception:
            pass
        return redirect(request.referrer or url_for('settings_page', tab='hosts'))


    @flask_app.route('/admin/db/backup', methods=['POST'])
    @login_required
    def backup_db_route():
        try:
            zip_path = backup_manager.create_backup_file()
            if not zip_path or not os.path.isfile(zip_path):
                flash('Не удалось создать бэкап БД.', 'danger')
                return redirect(request.referrer or url_for('settings_page', tab='panel'))

            return send_file(str(zip_path), as_attachment=True, download_name=os.path.basename(zip_path))
        except Exception as e:
            logger.error(f"Ошибка резервного копирования БД: {e}")
            flash('Ошибка при создании бэкапа.', 'danger')
            return redirect(request.referrer or url_for('settings_page', tab='panel'))

    @flask_app.route('/admin/db/restore', methods=['POST'])
    @login_required
    def restore_db_route():
        try:

            existing = (request.form.get('existing_backup') or '').strip()
            ok = False
            if existing:

                base = backup_manager.BACKUPS_DIR
                candidate = (base / existing).resolve()
                if str(candidate).startswith(str(base.resolve())) and os.path.isfile(candidate):
                    ok = backup_manager.restore_from_file(candidate)
                else:
                    flash('Выбранный бэкап не найден.', 'danger')
                    return redirect(request.referrer or url_for('settings_page', tab='panel'))
            else:

                file = request.files.get('db_file')
                if not file or file.filename == '':
                    flash('Файл для восстановления не выбран.', 'warning')
                    return redirect(request.referrer or url_for('settings_page', tab='panel'))
                filename = file.filename.lower()
                if not (filename.endswith('.zip') or filename.endswith('.db')):
                    flash('Поддерживаются только файлы .zip или .db', 'warning')
                    return redirect(request.referrer or url_for('settings_page', tab='panel'))
                ts = datetime.utcnow().strftime('%Y%m%d-%H%M%S')
                dest_dir = backup_manager.BACKUPS_DIR
                try:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                except Exception:
                    pass
                dest_path = dest_dir / f"uploaded-{ts}-{os.path.basename(filename)}"
                file.save(dest_path)
                ok = backup_manager.restore_from_file(dest_path)
            if ok:
                flash('Восстановление выполнено успешно.', 'success')
            else:
                flash('Восстановление не удалось. Проверьте файл и повторите.', 'danger')
            return redirect(request.referrer or url_for('settings_page', tab='panel'))
        except Exception as e:
            logger.error(f"Ошибка восстановления БД: {e}", exc_info=True)
            flash('Ошибка при восстановлении БД.', 'danger')
            return redirect(request.referrer or url_for('settings_page', tab='panel'))

    @flask_app.route('/update-host-subscription', methods=['POST'])
    @login_required
    def update_host_subscription_route():
        host_name = (request.form.get('host_name') or '').strip()
        sub_url = (request.form.get('host_subscription_url') or '').strip()
        if not host_name:
            flash('Не указан хост для обновления ссылки подписки.', 'danger')
            return redirect(url_for('settings_page', tab='hosts'))
        ok = update_host_subscription_url(host_name, sub_url or None)
        if ok:
            flash('Ссылка подписки для хоста обновлена.', 'success')
        else:
            flash('Не удалось обновить ссылку подписки для хоста (возможно, хост не найден).', 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/update-host-url', methods=['POST'])
    @login_required
    def update_host_url_route():
        host_name = (request.form.get('host_name') or '').strip()
        new_url = (request.form.get('host_url') or '').strip()
        if not host_name or not new_url:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'Укажите имя хоста и новый URL.'})
            flash('Укажите имя хоста и новый URL.', 'warning')
            return redirect(url_for('settings_page', tab='hosts'))
        ok = update_host_url(host_name, new_url)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': ok, 
                'message': 'URL хоста обновлён.' if ok else 'Не удалось обновить URL хоста.'
            })
        flash('URL хоста обновлён.' if ok else 'Не удалось обновить URL хоста.', 'success' if ok else 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/update-host-remnawave', methods=['POST'])
    @login_required
    def update_host_remnawave_route():
        host_name = (request.form.get('host_name') or '').strip()
        base_url = (request.form.get('remnawave_base_url') or '').strip()
        api_token = (request.form.get('remnawave_api_token') or '').strip()
        squad_uuid = (request.form.get('squad_uuid') or '').strip()
        if not host_name:
            flash('Не указан хост для обновления Remnawave-настроек.', 'danger')
            return redirect(url_for('settings_page', tab='hosts'))
        ok = update_host_remnawave_settings(
            host_name,
            remnawave_base_url=base_url or None,
            remnawave_api_token=api_token or None,
            squad_uuid=squad_uuid or None,
        )
        flash('Remnawave-настройки обновлены.' if ok else 'Не удалось обновить Remnawave-настройки.', 'success' if ok else 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/rename-host', methods=['POST'])
    @login_required
    def rename_host_route():
        old_name = (request.form.get('old_host_name') or '').strip()
        new_name = (request.form.get('new_host_name') or '').strip()
        if not old_name or not new_name:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'Введите старое и новое имя хоста.'})
            flash('Введите старое и новое имя хоста.', 'warning')
            return redirect(url_for('settings_page', tab='hosts'))
        ok = update_host_name(old_name, new_name)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': ok, 
                'message': 'Имя хоста обновлено.' if ok else 'Не удалось переименовать хост.'
            })
        flash('Имя хоста обновлено.' if ok else 'Не удалось переименовать хост.', 'success' if ok else 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/start-support-bot', methods=['POST'])
    @login_required
    def start_support_bot_route():
        loop = current_app.config.get('EVENT_LOOP')
        if loop and loop.is_running():
            _support_bot_controller.set_loop(loop)
        result = _support_bot_controller.start()
        
        # Check if it's an AJAX request
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            # Regular form submission
            flash(result['message'], 'success' if result['status'] == 'success' else 'danger')
            return redirect(request.referrer or url_for('settings_page'))
        else:
            # AJAX request - return JSON
            return jsonify({
                'success': result['status'] == 'success',
                'message': result['message']
            })

    def _wait_for_stop(controller, timeout: float = 5.0) -> bool:
        start = time.time()
        while time.time() - start < timeout:
            status = controller.get_status() or {}
            if not status.get('is_running'):
                return True
            time.sleep(0.1)
        return False

    @flask_app.route('/stop-support-bot', methods=['POST'])
    @login_required
    def stop_support_bot_route():
        result = _support_bot_controller.stop()
        _wait_for_stop(_support_bot_controller)
        flash(result['message'], 'success' if result['status'] == 'success' else 'danger')
        return redirect(request.referrer or url_for('settings_page'))

    @flask_app.route('/start-bot', methods=['POST'])
    @login_required
    def start_bot_route():
        result = _bot_controller.start()
        
        # Check if it's an AJAX request
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            # Regular form submission
            flash(result['message'], 'success' if result['status'] == 'success' else 'danger')
            return redirect(request.referrer or url_for('dashboard_page'))
        else:
            # AJAX request - return JSON
            return jsonify({
                'success': result['status'] == 'success',
                'message': result['message']
            })

    @flask_app.route('/stop-bot', methods=['POST'])
    @login_required
    def stop_bot_route():
        result = _bot_controller.stop()
        _wait_for_stop(_bot_controller)
        flash(result['message'], 'success' if result['status'] == 'success' else 'danger')
        return redirect(request.referrer or url_for('dashboard_page'))

    @flask_app.route('/stop-both-bots', methods=['POST'])
    @login_required
    def stop_both_bots_route():
        main_result = _bot_controller.stop()
        support_result = _support_bot_controller.stop()

        statuses = []
        categories = []
        for name, res in [('Основной бот', main_result), ('Support-бот', support_result)]:
            if res.get('status') == 'success':
                statuses.append(f"{name}: остановлен")
                categories.append('success')
            else:
                statuses.append(f"{name}: ошибка — {res.get('message')}")
                categories.append('danger')
        _wait_for_stop(_bot_controller)
        _wait_for_stop(_support_bot_controller)
        category = 'danger' if 'danger' in categories else 'success'
        message = ' | '.join(statuses)
        
        # Check if it's an AJAX request
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            # Regular form submission
            flash(message, category)
            return redirect(request.referrer or url_for('dashboard_page'))
        else:
            # AJAX request - return JSON
            return jsonify({
                'success': category == 'success',
                'message': message
            })

    @flask_app.route('/start-both-bots', methods=['POST'])
    @login_required
    def start_both_bots_route():
        main_result = _bot_controller.start()
        loop = current_app.config.get('EVENT_LOOP')
        if loop and loop.is_running():
            _support_bot_controller.set_loop(loop)
        support_result = _support_bot_controller.start()

        statuses = []
        categories = []
        for name, res in [('Основной бот', main_result), ('Support-бот', support_result)]:
            if res.get('status') == 'success':
                statuses.append(f"{name}: запущен")
                categories.append('success')
            else:
                statuses.append(f"{name}: ошибка — {res.get('message')}")
                categories.append('danger')
        category = 'danger' if 'danger' in categories else 'success'
        message = ' | '.join(statuses)
        
        # Check if it's an AJAX request
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            # Regular form submission
            flash(message, category)
            return redirect(request.referrer or url_for('settings_page'))
        else:
            # AJAX request - return JSON
            return jsonify({
                'success': category == 'success',
                'message': message
            })

    @flask_app.route('/users/ban/<int:user_id>', methods=['POST'])
    @login_required
    def ban_user_route(user_id):
        ban_user(user_id)
        flash(f'Пользователь {user_id} был заблокирован.', 'success')

        try:
            bot = _bot_controller.get_bot_instance()
            if bot:
                text = "🚫 Ваш аккаунт заблокирован администратором. Если это ошибка — напишите в поддержку."

                try:
                    support = (get_setting("support_bot_username") or get_setting("support_user") or "").strip()
                except Exception:
                    support = ""
                kb = InlineKeyboardBuilder()
                url: str | None = None
                if support:
                    if support.startswith("@"):
                        url = f"tg://resolve?domain={support[1:]}"
                    elif support.startswith("tg://"):
                        url = support
                    elif support.startswith("http://") or support.startswith("https://"):
                        try:
                            part = support.split("/")[-1].split("?")[0]
                            if part:
                                url = f"tg://resolve?domain={part}"
                        except Exception:
                            url = support
                    else:
                        url = f"tg://resolve?domain={support}"
                if url:
                    kb.button(text="🆘 Написать в поддержку", url=url)
                else:
                    kb.button(text="🆘 Поддержка", callback_data="show_help")
                loop = current_app.config.get('EVENT_LOOP')
                if loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(
                        bot.send_message(chat_id=user_id, text=text, reply_markup=kb.as_markup()),
                        loop
                    )
                else:
                    asyncio.run(bot.send_message(chat_id=user_id, text=text, reply_markup=kb.as_markup()))
        except Exception as e:
            logger.warning(f"Не удалось отправить уведомление о бане пользователю {user_id}: {e}")
        return redirect(url_for('users_page'))

    @flask_app.route('/users/unban/<int:user_id>', methods=['POST'])
    @login_required
    def unban_user_route(user_id):
        unban_user(user_id)
        flash(f'Пользователь {user_id} был разблокирован.', 'success')

        try:
            bot = _bot_controller.get_bot_instance()
            if bot:
                kb = InlineKeyboardBuilder()
                kb.row(keyboards.get_main_menu_button())
                text = "✅ Доступ к аккаунту восстановлен администратором."
                loop = current_app.config.get('EVENT_LOOP')
                if loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(
                        bot.send_message(chat_id=user_id, text=text, reply_markup=kb.as_markup()),
                        loop
                    )
                else:
                    asyncio.run(bot.send_message(chat_id=user_id, text=text, reply_markup=kb.as_markup()))
        except Exception as e:
            logger.warning(f"Не удалось отправить уведомление о разбане пользователю {user_id}: {e}")
        return redirect(url_for('users_page'))

    @flask_app.route('/users/revoke/<int:user_id>', methods=['POST'])
    @login_required
    def revoke_keys_route(user_id):
        keys_to_revoke = get_user_keys(user_id)
        success_count = 0
        total = len(keys_to_revoke)

        for key in keys_to_revoke:
            result = asyncio.run(remnawave_api.delete_client_on_host(key['host_name'], key['key_email']))
            if result:
                success_count += 1


        delete_user_keys(user_id)


        try:
            bot = _bot_controller.get_bot_instance()
            if bot:
                text = (
                    "❌ Ваши VPN‑ключи были отозваны администратором.\n"
                    f"Всего ключей: {total}\n"
                    f"Отозвано: {success_count}"
                )
                loop = current_app.config.get('EVENT_LOOP')
                if loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(bot.send_message(chat_id=user_id, text=text), loop)
                else:
                    asyncio.run(bot.send_message(chat_id=user_id, text=text))
        except Exception:
            pass

        message = (
            f"Все {total} ключей для пользователя {user_id} были успешно отозваны." if success_count == total
            else f"Удалось отозвать {success_count} из {total} ключей для пользователя {user_id}. Проверьте логи."
        )
        category = 'success' if success_count == total else 'warning'


        wants_json = 'application/json' in (request.headers.get('Accept') or '') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if wants_json:
            return jsonify({"ok": success_count == total, "message": message, "revoked": success_count, "total": total}), 200

        flash(message, category)
        return redirect(url_for('users_page'))

    @flask_app.route('/add-host', methods=['POST'])
    @login_required
    def add_host_route():
        name = (request.form.get('host_name') or '').strip()
        base_url = (request.form.get('remnawave_base_url') or '').strip()
        api_token = (request.form.get('remnawave_api_token') or '').strip()
        squad_uuid = (request.form.get('squad_uuid') or '').strip()
        if not name or not base_url or not api_token:
            flash('Укажите название хоста, базовый URL и API токен.', 'danger')
            return redirect(url_for('settings_page', tab='hosts'))


        try:
            create_host(
                name=name,
                url=base_url,
                user='',
                passwd='',
                inbound=0,
                subscription_url=None,
            )
        except Exception as e:
            logger.error(f"Не удалось создать хост '{name}': {e}")
            flash(f"Не удалось создать хост '{name}'.", 'danger')
            return redirect(url_for('settings_page', tab='hosts'))


        try:
            update_host_remnawave_settings(
                name,
                remnawave_base_url=base_url,
                remnawave_api_token=api_token,
                squad_uuid=squad_uuid or None,
            )
        except Exception as e:
            logger.error(f"Не удалось сохранить Remnawave-настройки для '{name}': {e}")
            flash('Хост создан, но Remnawave-настройки сохранить не удалось.', 'warning')
            return redirect(url_for('settings_page', tab='hosts'))

        flash(f"Хост '{name}' успешно добавлен.", 'success')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/delete-host/<path:host_name>', methods=['POST'])
    @login_required
    def delete_host_route(host_name):
        delete_host(host_name)
        flash(f"Хост '{host_name}' и все его тарифы были удалены.", 'success')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/add-plan', methods=['POST'])
    @login_required
    def add_plan_route():
        create_plan(
            host_name=request.form['host_name'],
            plan_name=request.form['plan_name'],
            months=int(request.form['months']),
            price=float(request.form['price'])
        )
        flash(f"Новый тариф для хоста '{request.form['host_name']}' добавлен.", 'success')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/delete-plan/<int:plan_id>', methods=['POST'])
    @login_required
    def delete_plan_route(plan_id):
        delete_plan(plan_id)
        flash("Тариф успешно удален.", 'success')
        return redirect(url_for('settings_page', tab='hosts'))

    @flask_app.route('/update-plan/<int:plan_id>', methods=['POST'])
    @login_required
    def update_plan_route(plan_id):
        plan_name = (request.form.get('plan_name') or '').strip()
        months = request.form.get('months')
        price = request.form.get('price')
        try:
            months_int = int(months)
            price_float = float(price)
        except (TypeError, ValueError):
            flash('Некорректные значения для месяцев или цены.', 'danger')
            return redirect(url_for('settings_page', tab='hosts'))

        if not plan_name:
            flash('Название тарифа не может быть пустым.', 'danger')
            return redirect(url_for('settings_page', tab='hosts'))

        ok = update_plan(plan_id, plan_name, months_int, price_float)
        if ok:
            flash('Тариф обновлён.', 'success')
        else:
            flash('Не удалось обновить тариф (возможно, он не найден).', 'danger')
        return redirect(url_for('settings_page', tab='hosts'))

    @csrf.exempt
    @flask_app.route('/yookassa-webhook', methods=['POST'])
    def yookassa_webhook_handler():
        try:
            event_json = request.json
            if event_json.get("event") == "payment.succeeded":
                metadata = event_json.get("object", {}).get("metadata", {})
                
                bot = _bot_controller.get_bot_instance()
                payment_processor = handlers.process_successful_payment

                if metadata and bot is not None and payment_processor is not None:
                    loop = current_app.config.get('EVENT_LOOP')
                    if loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(payment_processor(bot, metadata), loop)
                    else:
                        logger.error("YooKassa вебхук: цикл событий недоступен!")
            return 'OK', 200
        except Exception as e:
            logger.error(f"Ошибка в обработчике вебхука YooKassa: {e}", exc_info=True)
            return 'Error', 500
        
    @csrf.exempt
    @flask_app.route('/test-webhook', methods=['GET', 'POST'])
    def test_webhook():
        """Тестовый endpoint для проверки работы webhook сервера"""
        if request.method == 'GET':
            return f"Webhook server is running! Time: {datetime.now()}"
        else:
            return f"POST received! Data: {request.get_json() or request.form.to_dict()}"
    
    @csrf.exempt
    @flask_app.route('/debug-all', methods=['GET', 'POST', 'PUT', 'DELETE'])
    def debug_all_requests():
        """Endpoint для отладки всех входящих запросов"""
        print(f"[DEBUG] Received {request.method} request to /debug-all")
        print(f"[DEBUG] Headers: {dict(request.headers)}")
        print(f"[DEBUG] Form data: {request.form.to_dict()}")
        print(f"[DEBUG] JSON data: {request.get_json()}")
        print(f"[DEBUG] Args: {request.args.to_dict()}")
        
        return {
            "method": request.method,
            "headers": dict(request.headers),
            "form": request.form.to_dict(),
            "json": request.get_json(),
            "args": request.args.to_dict(),
            "timestamp": datetime.now().isoformat()
        }
    
    @csrf.exempt
    @flask_app.route('/yoomoney-webhook', methods=['POST'])
    def yoomoney_webhook_handler():
        """ЮMoney HTTP уведомление (кнопка/ссылка p2p). Подпись: sha1(notification_type&operation_id&amount&currency&datetime&sender&codepro&notification_secret&label)."""
        logger.info("🔔 Получен webhook от ЮMoney")
        
        try:
            form = request.form
            logger.info(f"📋 Данные webhook: {dict(form)}")
            
            required = [
                'notification_type', 'operation_id', 'amount', 'currency', 'datetime', 'sender', 'codepro', 'label', 'sha1_hash'
            ]
            if not all(k in form for k in required):
                logger.warning(f"❌ Отсутствуют обязательные поля. Доступно: {list(form.keys())}")
                return 'Bad Request', 400
            

            notification_type = form.get('notification_type', '')
            logger.info(f"📝 Тип уведомления: {notification_type}")
            if notification_type != 'p2p-incoming':
                logger.info(f"⏭️  Игнорируем тип уведомления: {notification_type}")
                return 'OK', 200
            

            codepro = form.get('codepro', '')
            if codepro.lower() == 'true':
                logger.info("🧪 Игнорируем тестовый платеж (codepro=true)")
                return 'OK', 200
            
            secret = get_setting('yoomoney_secret') or ''
            signature_str = "&".join([
                form.get('notification_type',''),
                form.get('operation_id',''),
                form.get('amount',''),
                form.get('currency',''),
                form.get('datetime',''),
                form.get('sender',''),
                form.get('codepro',''),
                secret,
                form.get('label',''),
            ])
            expected = hashlib.sha1(signature_str.encode('utf-8')).hexdigest()
            provided = (form.get('sha1_hash') or '').lower()
            if expected != provided:
                logger.warning("🔐 Неверная подпись")
                return 'Forbidden', 403
            

            payment_id = form.get('label')
            if not payment_id:
                logger.warning("🏷️  Пустой label")
                return 'OK', 200
            
            logger.info(f"💰 Обрабатываем платеж: {payment_id}")
            metadata = find_and_complete_pending_transaction(payment_id)
            if not metadata:
                logger.warning(f"❌ Метаданные не найдены для платежа: {payment_id}")
                return 'OK', 200
            
            logger.info(f"✅ Найдены метаданные для платежа {payment_id}: пользователь={metadata.get('user_id')}, сумма={metadata.get('price')}")
            bot = _bot_controller.get_bot_instance()
            loop = current_app.config.get('EVENT_LOOP')
            payment_processor = handlers.process_successful_payment
            if bot and loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(payment_processor(bot, metadata), loop)
                logger.info(f"🚀 Запущена обработка платежа: {payment_id}")
            else:
                logger.error("❌ Бот или цикл событий недоступен")
            return 'OK', 200
        except Exception as e:
            logger.error(f"💥 Ошибка в webhook ЮMoney: {e}", exc_info=True)
            return 'Error', 500

    @csrf.exempt
    @flask_app.route('/cryptobot-webhook', methods=['POST'])
    def cryptobot_webhook_handler():
        try:
            request_data = request.json
            
            if request_data and request_data.get('update_type') == 'invoice_paid':
                payload_data = request_data.get('payload', {})
                
                payload_string = payload_data.get('payload')
                
                if not payload_string:
                    logger.warning("CryptoBot вебхук: Получен оплаченный invoice, но payload пустой.")
                    return 'OK', 200

                parts = payload_string.split(':')
                if len(parts) < 9:
                    logger.error(f"CryptoBot вебхук: некорректный формат payload: {payload_string}")
                    return 'Error', 400

                metadata = {
                    "user_id": parts[0],
                    "months": parts[1],
                    "price": parts[2],
                    "action": parts[3],
                    "key_id": parts[4],
                    "host_name": parts[5],
                    "plan_id": parts[6],
                    "customer_email": parts[7] if parts[7] != 'None' else None,
                    "payment_method": parts[8]
                }

                if len(parts) >= 10:
                    metadata["promo_code"] = (parts[9] if parts[9] != 'None' else None)
                if len(parts) >= 11:
                    metadata["promo_discount"] = parts[10]
                
                bot = _bot_controller.get_bot_instance()
                loop = current_app.config.get('EVENT_LOOP')
                payment_processor = handlers.process_successful_payment

                if bot and loop and loop.is_running():

                    try:
                        _handle_promo_after_payment(metadata)
                    except Exception:
                        pass
                    asyncio.run_coroutine_threadsafe(payment_processor(bot, metadata), loop)
                else:
                    logger.error("CryptoBot вебхук: не удалось обработать платёж — бот или цикл событий не запущены.")

            return 'OK', 200
            
        except Exception as e:
            logger.error(f"Ошибка в обработчике вебхука CryptoBot: {e}", exc_info=True)
            return 'Error', 500
        
    @csrf.exempt
    @flask_app.route('/heleket-webhook', methods=['POST'])
    def heleket_webhook_handler():
        try:
            data = request.json
            logger.info(f"Получен вебхук Heleket: {data}")

            api_key = get_setting("heleket_api_key")
            if not api_key: return 'Error', 500

            sign = data.pop("sign", None)
            if not sign: return 'Error', 400
                
            sorted_data_str = json.dumps(data, sort_keys=True, separators=(",", ":"))
            
            base64_encoded = base64.b64encode(sorted_data_str.encode()).decode()
            raw_string = f"{base64_encoded}{api_key}"
            expected_sign = hashlib.md5(raw_string.encode()).hexdigest()

            if not compare_digest(expected_sign, sign):
                logger.warning("Heleket вебхук: недействительная подпись.")
                return 'Forbidden', 403

            if data.get('status') in ["paid", "paid_over"]:
                metadata_str = data.get('description')
                if not metadata_str: return 'Error', 400
                
                metadata = json.loads(metadata_str)

                try:
                    _handle_promo_after_payment(metadata)
                except Exception:
                    pass
                
                bot = _bot_controller.get_bot_instance()
                loop = current_app.config.get('EVENT_LOOP')
                payment_processor = handlers.process_successful_payment

                if bot and loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(payment_processor(bot, metadata), loop)
            
            return 'OK', 200
        except Exception as e:
            logger.error(f"Ошибка в обработчике вебхука Heleket: {e}", exc_info=True)
            return 'Error', 500
        
    @csrf.exempt
    @flask_app.route('/ton-webhook', methods=['POST'])
    def ton_webhook_handler():
        try:
            data = request.json
            logger.info(f"Получен вебхук TonAPI: {data}")

            if 'tx_id' in data:
                account_id = data.get('account_id')
                for tx in data.get('in_progress_txs', []) + data.get('txs', []):
                    in_msg = tx.get('in_msg')
                    if in_msg and in_msg.get('decoded_comment'):
                        payment_id = in_msg['decoded_comment']
                        amount_nano = int(in_msg.get('value', 0))
                        amount_ton = float(amount_nano / 1_000_000_000)

                        metadata = find_and_complete_ton_transaction(payment_id, amount_ton)
                        
                        if metadata:
                            logger.info(f"TON Payment successful for payment_id: {payment_id}")
                            bot = _bot_controller.get_bot_instance()
                            loop = current_app.config.get('EVENT_LOOP')
                            payment_processor = handlers.process_successful_payment

                            if bot and loop and loop.is_running():
                                asyncio.run_coroutine_threadsafe(payment_processor(bot, metadata), loop)
            
            return 'OK', 200
        except Exception as e:
            logger.error(f"Ошибка в обработчике вебхука TonAPI: {e}", exc_info=True)
            return 'Error', 500


    def _ym_get_redirect_uri():
        try:
            saved = (get_setting("yoomoney_redirect_uri") or "").strip()
        except Exception:
            saved = ""
        if saved:
            return saved
        root = request.url_root.rstrip('/')
        return f"{root}/yoomoney/callback"

    @flask_app.route('/yoomoney/connect')
    @login_required
    def yoomoney_connect_route():
        client_id = (get_setting('yoomoney_client_id') or '').strip()
        if not client_id:
            flash('Укажите YooMoney client_id в настройках.', 'warning')
            return redirect(url_for('settings_page', tab='payments'))
        redirect_uri = _ym_get_redirect_uri()
        scope = 'operation-history operation-details account-info'
        qs = urllib.parse.urlencode({
            'client_id': client_id,
            'response_type': 'code',
            'scope': scope,
            'redirect_uri': redirect_uri,
        })
        url = f"https://yoomoney.ru/oauth/authorize?{qs}"
        return redirect(url)

    @csrf.exempt
    @flask_app.route('/yoomoney/callback')
    def yoomoney_callback_route():
        code = (request.args.get('code') or '').strip()
        if not code:
            flash('YooMoney: не получен code из OAuth.', 'danger')
            return redirect(url_for('settings_page', tab='payments'))
        client_id = (get_setting('yoomoney_client_id') or '').strip()
        client_secret = (get_setting('yoomoney_client_secret') or '').strip()
        redirect_uri = _ym_get_redirect_uri()
        data = {
            'grant_type': 'authorization_code',
            'code': code,
            'client_id': client_id,
            'redirect_uri': redirect_uri,
        }
        if client_secret:
            data['client_secret'] = client_secret
        try:
            encoded = urllib.parse.urlencode(data).encode('utf-8')
            req = urllib.request.Request('https://yoomoney.ru/oauth/token', data=encoded, headers={'Content-Type': 'application/x-www-form-urlencoded'})
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp_text = resp.read().decode('utf-8', errors='ignore')
            try:
                payload = json.loads(resp_text)
            except Exception:
                payload = {}
            token = (payload.get('access_token') or '').strip()
            if not token:
                flash(f"Не удалось получить access_token от YooMoney: {payload}", 'danger')
                return redirect(url_for('settings_page', tab='payments'))
            update_setting('yoomoney_api_token', token)
            flash('YooMoney: токен успешно сохранён.', 'success')
        except Exception as e:
            logger.error(f"YooMoney OAuth callback error: {e}", exc_info=True)
            flash(f'Ошибка при обмене кода на токен: {e}', 'danger')
        return redirect(url_for('settings_page', tab='payments'))

    @flask_app.route('/yoomoney/check', methods=['GET','POST'])
    @login_required
    def yoomoney_check_route():
        token = (get_setting('yoomoney_api_token') or '').strip()
        if not token:
            return jsonify({'success': False, 'message': 'YooMoney: токен не задан.', 'type': 'warning'})

        try:
            req = urllib.request.Request('https://yoomoney.ru/api/account-info', headers={'Authorization': f'Bearer {token}'}, method='POST')
            with urllib.request.urlopen(req, timeout=15) as resp:
                ai_text = resp.read().decode('utf-8', errors='ignore')
                ai_status = resp.status
                ai_headers = dict(resp.headers)
        except Exception as e:
            return jsonify({'success': False, 'message': f'YooMoney account-info: ошибка запроса: {e}', 'type': 'error'})
        try:
            ai = json.loads(ai_text)
        except Exception:
            ai = {}
        if ai_status != 200:
            www = ai_headers.get('WWW-Authenticate', '')
            return jsonify({'success': False, 'message': f"YooMoney account-info HTTP {ai_status}. {www}", 'type': 'error'})
        account = ai.get('account') or ai.get('account_number') or '—'

        try:
            body = urllib.parse.urlencode({'records': '1'}).encode('utf-8')
            req2 = urllib.request.Request('https://yoomoney.ru/api/operation-history', data=body, headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/x-www-form-urlencoded'})
            with urllib.request.urlopen(req2, timeout=15) as resp2:
                oh_text = resp2.read().decode('utf-8', errors='ignore')
                oh_status = resp2.status
        except Exception as e:
            return jsonify({'success': False, 'message': f'YooMoney operation-history: ошибка запроса: {e}', 'type': 'warning'})
        
        if oh_status == 200:
            return jsonify({'success': True, 'message': f'YooMoney: токен валиден. Кошелёк: {account}', 'type': 'success'})
        elif oh_status is not None:
            return jsonify({'success': False, 'message': f'YooMoney operation-history HTTP {oh_status}. Проверьте scope operation-history и соответствие кошелька.', 'type': 'error'})
        else:
            return jsonify({'success': False, 'message': 'YooMoney: не удалось проверить operation-history.', 'type': 'warning'})


    @flask_app.route('/api/button-configs/<menu_type>')
    @login_required
    @csrf.exempt
    def get_button_configs_api(menu_type):
        """Get button configurations for a specific menu type"""
        try:
            configs = get_button_configs(menu_type)
            return jsonify({'success': True, 'data': configs})
        except Exception as e:
            logger.error(f"Error getting button configs for {menu_type}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/api/button-configs', methods=['POST'])
    @login_required
    @csrf.exempt
    def create_button_config_api():
        """Create a new button configuration"""
        try:
            data = request.json
            required_fields = ['menu_type', 'button_id', 'text']
            for field in required_fields:
                if field not in data:
                    return jsonify({'success': False, 'error': f'Missing required field: {field}'}), 400

            success = create_button_config(
                menu_type=data['menu_type'],
                button_id=data['button_id'],
                text=data['text'],
                callback_data=data.get('callback_data'),
                url=data.get('url'),
                row_position=data.get('row_position', 0),
                column_position=data.get('column_position', 0),
                button_width=data.get('button_width', 1),
                metadata=data.get('metadata')
            )
            
            if success:
                return jsonify({'success': True, 'message': 'Button configuration created'})
            else:
                return jsonify({'success': False, 'error': 'Failed to create button configuration'}), 500
        except Exception as e:
            logger.error(f"Error creating button config: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/api/button-configs/<int:button_id>', methods=['PUT'])
    @login_required
    @csrf.exempt
    def update_button_config_api(button_id):
        """Update an existing button configuration"""
        try:
            data = request.json
            logger.info(f"API update request for button {button_id}: {data}")
            
            success = update_button_config(
                button_id=button_id,
                text=data.get('text'),
                callback_data=data.get('callback_data'),
                url=data.get('url'),
                row_position=data.get('row_position'),
                column_position=data.get('column_position'),
                button_width=data.get('button_width'),
                is_active=data.get('is_active'),
                sort_order=data.get('sort_order'),
                metadata=data.get('metadata')
            )
            
            if success:
                logger.info(f"Successfully updated button {button_id}")
                return jsonify({'success': True, 'message': 'Button configuration updated'})
            else:
                logger.error(f"Failed to update button {button_id}")
                return jsonify({'success': False, 'error': 'Failed to update button configuration'}), 500
        except Exception as e:
            logger.error(f"Error updating button config {button_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/api/button-configs/<int:button_id>', methods=['DELETE'])
    @login_required
    @csrf.exempt
    def delete_button_config_api(button_id):
        """Delete a button configuration"""
        try:
            success = delete_button_config(button_id)
            if success:
                return jsonify({'success': True, 'message': 'Button configuration deleted'})
            else:
                return jsonify({'success': False, 'error': 'Failed to delete button configuration'}), 500
        except Exception as e:
            logger.error(f"Error deleting button config {button_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/api/button-configs/<menu_type>/reorder', methods=['POST'])
    @login_required
    @csrf.exempt
    def reorder_button_configs_api(menu_type):
        """Reorder button configurations for a menu type"""
        try:
            data = request.json
            button_orders = data.get('button_orders', [])


            
            success = reorder_button_configs(menu_type, button_orders)
            
            if success:
                logger.info(f"Successfully reordered buttons for {menu_type}")
                return jsonify({'success': True, 'message': 'Button configurations reordered'})
            else:
                logger.error(f"Failed to reorder buttons for {menu_type}")
                return jsonify({'success': False, 'error': 'Failed to reorder button configurations'}), 500
        except Exception as e:
            logger.error(f"Error reordering button configs for {menu_type}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/api/button-configs/<menu_type>/reset', methods=['POST'])
    @login_required
    @csrf.exempt
    def reset_button_configs_api(menu_type):
        """Reset button configurations to default for a menu type"""
        try:
            success = reset_button_configs_to_default(menu_type)
            
            if success:
                logger.info(f"Successfully reset buttons to default for {menu_type}")
                return jsonify({'success': True, 'message': 'Button configurations reset to default'})
            else:
                logger.error(f"Failed to reset buttons for {menu_type}")
                return jsonify({'success': False, 'error': 'Failed to reset button configurations'}), 500
        except Exception as e:
            logger.error(f"Error resetting button configs for {menu_type}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @flask_app.route('/button-constructor')
    @login_required
    def button_constructor_page():
        """Button constructor page"""
        template_data = get_common_template_data()
        return render_template('button_constructor.html', **template_data)

    @flask_app.route('/admin/profile')
    @login_required
    def admin_profile_page():
        """Admin profile page"""
        # Get admin profile data from settings
        admin_name = get_setting('admin_name') or 'Admin'
        admin_email = get_setting('admin_email') or 'admin@remnawave.com'
        admin_description = get_setting('admin_description') or 'Системный администратор Remnawave'
        
        # Get real statistics
        try:
            # Basic stats
            total_users = get_user_count()
            total_keys = get_total_keys_count()
            total_revenue = get_total_spent_sum()
            total_hosts = len(get_all_hosts())
            
            # Daily stats for trends - получаем данные за последние 7 дней
            daily_stats = get_daily_stats_for_charts(days=7)  # Last 7 days
            
            # Данные за сегодня и вчера
            today = datetime.now().strftime('%Y-%m-%d')
            yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
            
            # Получаем данные пользователей
            users_data = daily_stats.get('users', {})
            today_users = users_data.get(today, 0)
            yesterday_users = users_data.get(yesterday, 0)
            
            # Получаем данные ключей
            keys_data = daily_stats.get('keys', {})
            today_keys = keys_data.get(today, 0)
            yesterday_keys = keys_data.get(yesterday, 0)
            
            # Получаем данные доходов
            revenue_data = daily_stats.get('revenue', {})
            today_revenue = revenue_data.get(today, 0)
            yesterday_revenue = revenue_data.get(yesterday, 0)
            
            # Calculate growth percentages
            user_growth = 0
            if yesterday_users > 0:
                user_growth = ((today_users - yesterday_users) / yesterday_users) * 100
            
            keys_growth = 0
            if yesterday_keys > 0:
                keys_growth = ((today_keys - yesterday_keys) / yesterday_keys) * 100
            
            revenue_growth = 0
            if yesterday_revenue > 0:
                revenue_growth = ((today_revenue - yesterday_revenue) / yesterday_revenue) * 100
            
            # Weekly stats - суммируем все значения за неделю
            week_users = sum(users_data.values()) if users_data else 0
            week_keys = sum(keys_data.values()) if keys_data else 0
            week_revenue = sum(revenue_data.values()) if revenue_data else 0
            
            # Server status - безопасная обработка
            try:
                hosts = get_all_hosts()
                online_hosts = 0
                offline_hosts = 0
                for host in hosts:
                    try:
                        # Simple check - if host has recent data, consider it online
                        latest_speedtest = get_latest_speedtest(host.get('host_name', ''))
                        if latest_speedtest:
                            online_hosts += 1
                        else:
                            offline_hosts += 1
                    except:
                        offline_hosts += 1
            except:
                hosts = []
                online_hosts = 0
                offline_hosts = 0
            
            
            admin_stats = {
                'total_users': total_users,
                'total_keys': total_keys,
                'total_revenue': total_revenue,
                'total_hosts': total_hosts,
                'today_users': today_users,
                'today_keys': today_keys,
                'today_revenue': today_revenue,
                'week_users': week_users,
                'week_keys': week_keys,
                'week_revenue': week_revenue,
                'user_growth': user_growth,
                'keys_growth': keys_growth,
                'revenue_growth': revenue_growth,
                'online_hosts': online_hosts,
                'offline_hosts': offline_hosts
            }
            
        except Exception as e:
            logger.error(f"Error getting admin stats: {e}", exc_info=True)
            admin_stats = {
                'total_users': 0,
                'total_keys': 0,
                'total_revenue': 0,
                'total_hosts': 0,
                'today_users': 0,
                'today_keys': 0,
                'today_revenue': 0,
                'week_users': 0,
                'week_keys': 0,
                'week_revenue': 0,
                'user_growth': 0,
                'keys_growth': 0,
                'revenue_growth': 0,
                'online_hosts': 0,
                'offline_hosts': 0
            }
        
        template_data = get_common_template_data()
        template_data.update({
            'admin_name': admin_name,
            'admin_email': admin_email,
            'admin_description': admin_description,
            'admin_stats': admin_stats
        })
        return render_template('admin_profile.html', **template_data)

    @flask_app.route('/admin/profile/update', methods=['POST'])
    @login_required
    def update_admin_profile_route():
        """Update admin profile (password change)"""
        try:
            current_password = request.form.get('current_password', '').strip()
            new_password = request.form.get('new_password', '').strip()
            confirm_password = request.form.get('confirm_password', '').strip()
            
            # Validate input
            if not current_password or not new_password or not confirm_password:
                flash('Все поля обязательны для заполнения', 'error')
                return redirect(url_for('admin_profile_page'))
            
            if new_password != confirm_password:
                flash('Пароли не совпадают', 'error')
                return redirect(url_for('admin_profile_page'))
            
            if len(new_password) < 6:
                flash('Пароль должен содержать минимум 6 символов', 'error')
                return redirect(url_for('admin_profile_page'))
            
            # Get admin user
            admin_user = get_user(1)  # Assuming admin has user_id = 1
            if not admin_user:
                flash('Пользователь не найден', 'error')
                return redirect(url_for('admin_profile_page'))
            
            # Verify current password
            current_password_hash = hashlib.sha256(current_password.encode()).hexdigest()
            if current_password_hash != admin_user.get('password_hash'):
                flash('Неверный текущий пароль', 'error')
                return redirect(url_for('admin_profile_page'))
            
            # Update password
            new_password_hash = hashlib.sha256(new_password.encode()).hexdigest()
            success = update_setting('admin_password_hash', new_password_hash)
            
            if success:
                flash('Пароль успешно изменен', 'success')
            else:
                flash('Ошибка при изменении пароля', 'error')
            
        except Exception as e:
            logger.error(f"Error updating admin profile: {e}")
            flash('Произошла ошибка при обновлении профиля', 'error')
        
        return redirect(url_for('admin_profile_page'))

    @flask_app.route('/admin/profile/info/update', methods=['POST'])
    @login_required
    def update_admin_profile_info_route():
        """Update admin profile information (name, email, description)"""
        try:
            admin_name = request.form.get('admin_name', '').strip()
            admin_email = request.form.get('admin_email', '').strip()
            admin_description = request.form.get('admin_description', '').strip()
            
            # Validate input
            if not admin_name:
                flash('Имя администратора не может быть пустым', 'error')
                return redirect(url_for('admin_profile_page'))
            
            if not admin_email or '@' not in admin_email:
                flash('Введите корректный email адрес', 'error')
                return redirect(url_for('admin_profile_page'))
            
            # Update admin profile information
            success_name = update_setting('admin_name', admin_name)
            success_email = update_setting('admin_email', admin_email)
            success_description = update_setting('admin_description', admin_description)
            
            if success_name and success_email and success_description:
                flash('Информация профиля успешно обновлена', 'success')
            else:
                flash('Ошибка при обновлении информации профиля', 'error')
            
        except Exception as e:
            logger.error(f"Error updating admin profile info: {e}")
            flash('Произошла ошибка при обновлении информации профиля', 'error')
        
        return redirect(url_for('admin_profile_page'))

    @flask_app.route('/api/version')
    @login_required
    def get_version_info():
        """API для получения информации о версии"""
        try:
            version_info = version_manager.get_version_info()
            return jsonify(version_info)
        except Exception as e:
            logger.error(f"Error getting version info: {e}")
            return jsonify({'error': str(e)}), 500

    @flask_app.route('/api/version/check-updates')
    @login_required
    def check_for_updates():
        """API для проверки обновлений"""
        try:
            import asyncio
            loop = current_app.config.get('EVENT_LOOP')
            if loop and loop.is_running():
                # Запускаем в существующем цикле событий
                future = asyncio.run_coroutine_threadsafe(
                    version_manager.check_for_updates(), 
                    loop
                )
                update_info = future.result(timeout=10)
            else:
                # Создаем новый цикл событий
                update_info = asyncio.run(version_manager.check_for_updates())
            
            return jsonify(update_info)
        except Exception as e:
            logger.error(f"Error checking for updates: {e}")
            return jsonify({'error': str(e)}), 500

    @flask_app.route('/api/version/update', methods=['POST'])
    @login_required
    def update_project():
        """API для обновления проекта"""
        try:
            # Проверяем CSRF токен для AJAX запросов
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                csrf_token_header = request.headers.get('X-CSRFToken')
                if not csrf_token_header:
                    return jsonify({
                        'success': False,
                        'message': 'CSRF токен отсутствует'
                    }), 400
                    
                # Проверяем токен (упрощенная проверка)
                from flask_wtf.csrf import validate_csrf
                try:
                    validate_csrf(csrf_token_header)
                except Exception:
                    return jsonify({
                        'success': False,
                        'message': 'Неверный CSRF токен'
                    }), 400
            
            import asyncio
            loop = current_app.config.get('EVENT_LOOP')
            if loop and loop.is_running():
                # Запускаем в существующем цикле событий
                future = asyncio.run_coroutine_threadsafe(
                    version_manager.update_project(), 
                    loop
                )
                success, message = future.result(timeout=60)
            else:
                # Создаем новый цикл событий
                success, message = asyncio.run(version_manager.update_project())
            
            return jsonify({
                'success': success,
                'message': message
            })
        except Exception as e:
            logger.error(f"Error updating project: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка при обновлении: {str(e)}'
            }), 500

    # ==================== УПРАВЛЕНИЕ ЛИЦЕНЗИЯМИ ====================
    
    @flask_app.route('/admin/licenses')
    @login_required
    @license_server_required
    def admin_licenses():
        """Страница управления лицензиями"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        license_manager = LicenseManager(DB_FILE)
        licenses = license_manager.get_all_licenses()
        
        active_count = sum(1 for l in licenses if l['is_active'])
        total_activations = sum(l.get('active_count', 0) for l in licenses)
        
        return render_template(
            'licenses.html',
            licenses=licenses,
            active_count=active_count,
            total_activations=total_activations
        )
    
    @flask_app.route('/admin/licenses/generate', methods=['POST'])
    @login_required
    @license_server_required
    def generate_license():
        """Генерация новой лицензии"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            data = request.get_json()
            
            license_manager = LicenseManager(DB_FILE)
            
            success, message, license_key = license_manager.generate_license(
                customer_name=data.get('customer_name'),
                customer_email=data.get('customer_email'),
                max_activations=int(data.get('max_activations', 1)),
                expires_days=int(data['expires_days']) if data.get('expires_days') else None,
                notes=data.get('notes')
            )
            
            return jsonify({
                'success': success,
                'message': message,
                'license_key': license_key
            })
            
        except Exception as e:
            logger.error(f"Ошибка генерации лицензии: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/licenses/activations', methods=['POST'])
    @login_required
    @license_server_required
    def get_license_activations():
        """Получить активации лицензии"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            data = request.get_json()
            license_key = data.get('license_key')
            
            if not license_key:
                return jsonify({'error': 'Лицензионный ключ не предоставлен'}), 400
            
            license_manager = LicenseManager(DB_FILE)
            activations = license_manager.get_license_activations(license_key)
            
            return jsonify({
                'success': True,
                'activations': activations
            })
            
        except Exception as e:
            logger.error(f"Ошибка получения активаций: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @flask_app.route('/admin/licenses/toggle', methods=['POST'])
    @login_required
    @license_server_required
    def toggle_license():
        """Активация/деактивация лицензии"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            data = request.get_json()
            license_key = data.get('license_key')
            activate = data.get('activate', False)
            
            if not license_key:
                return jsonify({'success': False, 'message': 'Ключ не предоставлен'}), 400
            
            license_manager = LicenseManager(DB_FILE)
            
            # Обновляем статус в базе
            import sqlite3
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            
            key_hash = license_manager._hash_key(license_key)
            cursor.execute("""
                UPDATE license_keys
                SET is_active = ?
                WHERE key_hash = ?
            """, (1 if activate else 0, key_hash))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': f"Лицензия {'активирована' if activate else 'деактивирована'}"
            })
            
        except Exception as e:
            logger.error(f"Ошибка изменения статуса лицензии: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/licenses/delete', methods=['POST'])
    @login_required
    @license_server_required
    def delete_license():
        """Удаление лицензии"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            data = request.get_json()
            license_key = data.get('license_key')
            
            if not license_key:
                return jsonify({'success': False, 'message': 'Ключ не предоставлен'}), 400
            
            license_manager = LicenseManager(DB_FILE)
            
            import sqlite3
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            
            key_hash = license_manager._hash_key(license_key)
            
            # Удаляем активации
            cursor.execute("""
                DELETE FROM license_activations
                WHERE license_id IN (SELECT id FROM license_keys WHERE key_hash = ?)
            """, (key_hash,))
            
            # Удаляем лицензию
            cursor.execute("""
                DELETE FROM license_keys WHERE key_hash = ?
            """, (key_hash,))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': 'Лицензия удалена'
            })
            
        except Exception as e:
            logger.error(f"Ошибка удаления лицензии: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/licenses/deactivate-server', methods=['POST'])
    @login_required
    @license_server_required
    def deactivate_server():
        """Отзыв активации для конкретного сервера"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            data = request.get_json()
            license_key = data.get('license_key')
            fingerprint = data.get('server_fingerprint')
            
            if not license_key or not fingerprint:
                return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400
            
            license_manager = LicenseManager(DB_FILE)
            success, message = license_manager.deactivate_license(license_key, fingerprint)
            
            return jsonify({
                'success': success,
                'message': message
            })
            
        except Exception as e:
            logger.error(f"Ошибка отзыва активации: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/license-logs')
    @login_required
    @license_server_required
    def admin_license_logs():
        """Страница логов проверки лицензий"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        try:
            license_manager = LicenseManager(DB_FILE)
            logs = license_manager.get_license_check_logs(limit=100)
            
            return render_template('license_logs.html', logs=logs)
        except Exception as e:
            logger.error(f"Ошибка загрузки логов: {e}")
            return render_template('license_logs.html', logs=[], error=str(e))

    # ==================== УПРАВЛЕНИЕ ОБНОВЛЕНИЯМИ ====================
    
    @flask_app.route('/admin/updates')
    @login_required
    @license_server_required
    def admin_updates():
        """Страница управления обновлениями"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        
        license_manager = LicenseManager(DB_FILE)
        
        # Получаем список версий из базы
        import sqlite3
        conn = sqlite3.connect(DB_FILE)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM update_versions
            ORDER BY release_date DESC
        """)
        
        versions = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        return render_template('updates.html', versions=versions)
    
    # Отключаем CSRF для загрузки файлов (проверяем вручную внутри)
    @csrf.exempt
    @flask_app.route('/admin/updates/upload', methods=['POST'])
    @login_required
    @license_server_required
    def upload_update():
        """Загрузка нового обновления"""
        from shop_bot.data_manager.license_manager import LicenseManager
        from shop_bot.data_manager.database import DB_FILE
        from pathlib import Path
        import os
        from werkzeug.utils import secure_filename
        
        try:
            if 'file' not in request.files:
                return jsonify({'success': False, 'message': 'Файл не предоставлен'}), 400
            
            file = request.files['file']
            if file.filename == '':
                return jsonify({'success': False, 'message': 'Файл не выбран'}), 400
            
            version = request.form.get('version')
            project_type = request.form.get('project_type', 'remnawave-shopbot')
            changelog = request.form.get('changelog')
            is_stable = request.form.get('is_stable') == '1'
            
            if not version or not changelog:
                return jsonify({'success': False, 'message': 'Заполните все обязательные поля'}), 400
            
            # Валидация project_type
            if project_type not in ['remnawave-shopbot', '3xui-shopbot']:
                project_type = 'remnawave-shopbot'
            
            # Создаем директорию для хранения обновлений в data/updates
            # Используем путь внутри смонтированного volume
            from pathlib import Path
            import os
            
            # Путь к корню проекта (смонтированный volume)
            project_root = Path('/app/project')
            updates_dir = project_root / 'data' / 'updates'
            updates_dir.mkdir(parents=True, exist_ok=True)
            
            # Проверяем формат файла - .tar.gz или .zip
            original_filename = secure_filename(file.filename)
            if original_filename.endswith('.tar.gz'):
                file_ext = '.tar.gz'
            elif original_filename.endswith('.zip'):
                file_ext = '.zip'
            else:
                return jsonify({
                    'success': False,
                    'message': 'Поддерживаются только форматы .tar.gz и .zip'
                }), 400
            
            # Сохраняем файл с названием в зависимости от типа проекта
            filename = secure_filename(f"{project_type}-{version}{file_ext}")
            file_path = updates_dir / filename
            file.save(str(file_path))
            
            # Сохраняем относительный путь от project_root для переносимости
            relative_path = f"data/updates/{filename}"
            
            # Добавляем версию в базу
            license_manager = LicenseManager(DB_FILE)
            success, message = license_manager.add_update_version(
                version=version,
                changelog=changelog,
                file_path=relative_path,
                is_stable=is_stable,
                project_type=project_type
            )
            
            if not success:
                # Удаляем файл если не удалось добавить в базу
                file_path.unlink(missing_ok=True)
                return jsonify({'success': False, 'message': message}), 400
            
            return jsonify({
                'success': True,
                'message': 'Обновление успешно загружено',
                'version': version
            })
            
        except Exception as e:
            logger.error(f"Ошибка загрузки обновления: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/updates/download-archive/<version>')
    def download_archive_direct(version: str):
        """Прямое скачивание архива (публичный endpoint для установщика)"""
        from shop_bot.data_manager.database import DB_FILE
        from pathlib import Path
        import sqlite3
        
        try:
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            conn.close()
            
            if not version_info:
                return jsonify({'error': 'Версия не найдена'}), 404
            
            version_data = dict(version_info)
            
            if version_data.get('file_path'):
                file_path = Path(version_data['file_path'])
                
                # Если путь относительный, делаем его абсолютным относительно project root
                if not file_path.is_absolute():
                    project_root = Path('/app/project')
                    file_path = project_root / file_path
                
                if file_path.exists():
                    return send_file(
                        str(file_path),
                        as_attachment=True,
                        download_name=file_path.name
                    )
                else:
                    logger.error(f"Файл не найден: {file_path}")
                    logger.error(f"Искали в: {file_path}")
            
            return jsonify({'error': 'Файл не найден'}), 404
            
        except Exception as e:
            logger.error(f"Ошибка скачивания архива: {e}")
            return jsonify({'error': str(e)}), 500
    
    @flask_app.route('/admin/updates/download/<version>')
    def download_update_installer(version: str):
        """Скачать установочный скрипт с автоматической установкой"""
        from flask import Response
        from shop_bot.data_manager.database import DB_FILE
        import sqlite3
        
        try:
            # Получаем информацию о версии из базы данных
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT project_type FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            conn.close()
            
            if not version_info:
                return jsonify({'error': 'Версия не найдена'}), 404
            
            project_type = version_info['project_type'] if version_info['project_type'] else 'remnawave-shopbot'
            
            # URL для скачивания архива и API
            # Используем заголовки от Nginx для правильного внешнего URL
            scheme = request.headers.get('X-Forwarded-Proto', request.scheme)
            
            # Получаем хост с портом (если есть)
            # request.host уже включает порт, если он нестандартный
            host = request.host
            
            # Если порт не включен в host, проверяем X-Forwarded-Port
            if ':' not in host:
                forwarded_port = request.headers.get('X-Forwarded-Port')
                if forwarded_port and forwarded_port not in ('80', '443'):
                    host = f"{host}:{forwarded_port}"
            
            base_url = f"{scheme}://{host}"
            archive_url = f"{base_url}/admin/updates/download-archive/{version}"
            
            logger.info(f"Generated installer URL with base_url: {base_url}, project_type: {project_type}")
            
            # Определяем название проекта для отображения
            project_display_name = "3xui ShopBot" if project_type == "3xui-shopbot" else "Remnawave ShopBot"
            
            # Генерируем установочный скрипт
            script_content = f"""#!/bin/bash
# Автоматический установщик {project_display_name} v{version}
# С проверкой лицензии

set -e

echo "════════════════════════════════════════════════════════"
echo "  Установка {project_display_name} v{version}"
echo "════════════════════════════════════════════════════════"
echo ""

# Цвета
RED='\\033[0;31m'
GREEN='\\033[0;32m'
YELLOW='\\033[1;33m'
BLUE='\\033[0;34m'
NC='\\033[0m' # No Color

# Запрос лицензионного ключа
echo -e "${{YELLOW}}🔐 Введите ваш лицензионный ключ:${{NC}}"
read -p "Ключ: " LICENSE_KEY < /dev/tty

if [ -z "$LICENSE_KEY" ]; then
    echo -e "${{RED}}❌ Лицензионный ключ не указан!${{NC}}"
    exit 1
fi

echo ""
echo -e "${{GREEN}}✓${{NC}} Ключ получен: ${{LICENSE_KEY:0:8}}..."
echo ""

# Генерация отпечатка сервера
echo -e "${{YELLOW}}📝 Генерация отпечатка сервера...${{NC}}"
SERVER_FINGERPRINT=$(cat /etc/machine-id 2>/dev/null || \
                     cat /var/lib/dbus/machine-id 2>/dev/null || \
                     hostname | md5sum | cut -d' ' -f1)

echo -e "${{GREEN}}✓${{NC}} Отпечаток: ${{SERVER_FINGERPRINT:0:16}}..."
echo ""

# Проверка лицензии через API
echo -e "${{YELLOW}}🔍 Проверка лицензии...${{NC}}"

# Формируем URL
API_URL="{base_url}/api/v1/license/validate"

# Выполняем запрос (curl с встроенными таймаутами и игнорированием SSL)
set +e  # Временно отключаем exit on error
API_RESPONSE=$(curl -s -k --connect-timeout 10 --max-time 15 -X POST "$API_URL" \\
    -H "Content-Type: application/json" \\
    -d '{{"license_key":"'"$LICENSE_KEY"'","server_fingerprint":"'"$SERVER_FINGERPRINT"'","version":"{version}"}}' 2>&1)
CURL_CODE=$?
set -e  # Включаем обратно

# Проверка результата
if [ $CURL_CODE -eq 0 ] && echo "$API_RESPONSE" | grep -q '"valid":true'; then
    # Успех - валидная лицензия
    echo -e "${{GREEN}}✓${{NC}} Лицензия действительна"
elif [ $CURL_CODE -eq 0 ]; then
    # Получен ответ, но лицензия невалидна
    echo -e "${{RED}}✗${{NC}} Неверный лицензионный ключ или лицензия неактивна"
    if echo "$API_RESPONSE" | grep -q '"message"'; then
        ERROR_MSG=$(echo "$API_RESPONSE" | grep -o '"message":"[^"]*"' | cut -d'"' -f4)
        echo -e "${{RED}}   $ERROR_MSG${{NC}}"
    fi
    exit 1
elif [ $CURL_CODE -eq 28 ]; then
    # Таймаут
    echo -e "${{RED}}✗${{NC}} Превышен таймаут ожидания сервера"
    exit 1
elif [ $CURL_CODE -eq 7 ]; then
    # Не удалось подключиться
    echo -e "${{RED}}✗${{NC}} Не удалось подключиться к серверу лицензий"
    exit 1
elif [ $CURL_CODE -eq 22 ]; then
    # HTTP ошибка (4xx, 5xx)
    echo -e "${{RED}}✗${{NC}} Сервер лицензий вернул ошибку"
    exit 1
else
    # Другая ошибка curl
    echo -e "${{RED}}✗${{NC}} Ошибка соединения с сервером лицензий (код: $CURL_CODE)"
    exit 1
fi
echo ""

# Определение директории проекта в зависимости от типа
PROJECT_TYPE="{project_type}"

# Определяем директории для обоих типов проектов
REMNAWAVE_DIR="/root/remnawave-shopbot"
OLD_3XUI_DIR="/root/3xui-shopbot"

# Логика выбора директории проекта
if [ "$PROJECT_TYPE" = "3xui-shopbot" ]; then
    # Для 3xui-shopbot: используем существующую директорию remnawave-shopbot если она есть
    if [ -d "$REMNAWAVE_DIR" ]; then
        PROJECT_DIR="$REMNAWAVE_DIR"
        echo -e "${{YELLOW}}ℹ️  Обнаружена установка в $REMNAWAVE_DIR - будет использована для 3xui-shopbot${{NC}}"
    elif [ -d "$OLD_3XUI_DIR" ]; then
        PROJECT_DIR="$OLD_3XUI_DIR"
    else
        PROJECT_DIR="$OLD_3XUI_DIR"
        mkdir -p "$PROJECT_DIR"
    fi
else
    # Для remnawave-shopbot: используем существующую директорию 3xui-shopbot если она есть
    if [ -d "$OLD_3XUI_DIR" ]; then
        PROJECT_DIR="$OLD_3XUI_DIR"
        echo -e "${{YELLOW}}ℹ️  Обнаружена установка в $OLD_3XUI_DIR - будет использована для remnawave-shopbot${{NC}}"
    elif [ -d "$REMNAWAVE_DIR" ]; then
        PROJECT_DIR="$REMNAWAVE_DIR"
    else
        PROJECT_DIR="$REMNAWAVE_DIR"
        mkdir -p "$PROJECT_DIR"
    fi
fi

cd "$PROJECT_DIR"
INSTALL_DIR="$PWD"
echo -e "${{GREEN}}✓${{NC}} Рабочая директория: $INSTALL_DIR"
echo ""

# Определяем нужен ли sudo
SUDO=""
if [ "$EUID" -ne 0 ]; then
    SUDO="sudo"
fi

# Определение режима: обновление или новая установка (ПЕРЕД распаковкой)
IS_NEW_INSTALL=true
IS_UPDATE=false
IS_MIGRATION=false

if [ -f "docker-compose.yml" ]; then
    IS_NEW_INSTALL=false
    IS_UPDATE=true
    
    # Проверяем, нужна ли миграция имени контейнера
    if [ "$PROJECT_TYPE" = "remnawave-shopbot" ] && grep -q "3xui-shopbot" docker-compose.yml 2>/dev/null; then
        IS_MIGRATION=true
        echo -e "${{GREEN}}ℹ️  Обнаружена установка 3xui-shopbot - выполняется миграция на remnawave-shopbot${{NC}}"
        
        # Обновляем имя контейнера в docker-compose.yml
        sed -i 's/3xui-shopbot/remnawave-shopbot/g' docker-compose.yml
    elif [ "$PROJECT_TYPE" = "3xui-shopbot" ] && grep -q "remnawave-shopbot" docker-compose.yml 2>/dev/null; then
        IS_MIGRATION=true
        echo -e "${{GREEN}}ℹ️  Обнаружена установка remnawave-shopbot - выполняется миграция на 3xui-shopbot${{NC}}"
        
        # Обновляем имя контейнера в docker-compose.yml
        sed -i 's/remnawave-shopbot/3xui-shopbot/g' docker-compose.yml
    else
        echo -e "${{GREEN}}ℹ️  Обнаружена существующая установка - режим обновления${{NC}}"
    fi
else
    echo -e "${{GREEN}}ℹ️  Новая установка${{NC}}"
fi

echo ""

# Сохранение лицензии
mkdir -p "$INSTALL_DIR/.license"
echo "$LICENSE_KEY" > "$INSTALL_DIR/.license/key"
echo "$SERVER_FINGERPRINT" > "$INSTALL_DIR/.license/fingerprint"

# Проверка и установка зависимостей
echo -e "${{YELLOW}}🔧 Проверка зависимостей...${{NC}}"

if ! command -v docker &> /dev/null; then
    echo -e "${{YELLOW}}⚙️  Установка Docker (может занять несколько минут)...${{NC}}"
    curl -fsSL https://get.docker.com | $SUDO sh > /dev/null 2>&1
    $SUDO systemctl start docker > /dev/null 2>&1
    $SUDO systemctl enable docker > /dev/null 2>&1
    echo -e "${{GREEN}}✓${{NC}} Docker установлен"
else
    echo -e "${{GREEN}}✓${{NC}} Docker установлен"
fi

if ! command -v docker-compose &> /dev/null; then
    echo -e "${{YELLOW}}⚙️  Установка docker-compose...${{NC}}"
    
    # Ждем освобождения apt lock
    while $SUDO fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || $SUDO fuser /var/lib/apt/lists/lock >/dev/null 2>&1; do
        echo -e "${{YELLOW}}⏳ Ожидание освобождения apt...${{NC}}"
        sleep 2
    done
    
    export DEBIAN_FRONTEND=noninteractive
    export DEBCONF_NONINTERACTIVE_SEEN=true
    
    $SUDO apt-get update -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold"
    $SUDO apt-get install -y --no-install-recommends -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" docker-compose
    
    unset DEBIAN_FRONTEND
    unset DEBCONF_NONINTERACTIVE_SEEN
    echo -e "${{GREEN}}✓${{NC}} docker-compose установлен"
else
    echo -e "${{GREEN}}✓${{NC}} docker-compose установлен"
fi

echo ""

# Скачивание архива
echo -e "${{YELLOW}}📥 Скачивание архива...${{NC}}"

# Определяем имя временного файла
TEMP_ARCHIVE="update-{version}.tmp"

# Скачиваем файл
if command -v curl &> /dev/null; then
    HTTP_CODE=$(curl -s -k -w "%{{http_code}}" -L "{archive_url}" -o "$TEMP_ARCHIVE")
    if [ "$HTTP_CODE" != "200" ]; then
        echo -e "${{RED}}✗${{NC}} Ошибка скачивания (HTTP: $HTTP_CODE)"
        rm -f "$TEMP_ARCHIVE"
        exit 1
    fi
elif command -v wget &> /dev/null; then
    wget -q --no-check-certificate "{archive_url}" -O "$TEMP_ARCHIVE" 2>/dev/null
    if [ $? -ne 0 ]; then
        echo -e "${{RED}}✗${{NC}} Ошибка скачивания"
        rm -f "$TEMP_ARCHIVE"
        exit 1
    fi
else
    echo -e "${{RED}}✗${{NC}} Не найден curl или wget!"
    exit 1
fi

# Определяем тип архива по содержимому
if file "$TEMP_ARCHIVE" | grep -q "gzip"; then
    ARCHIVE_TYPE="tar.gz"
elif file "$TEMP_ARCHIVE" | grep -q "Zip"; then
    ARCHIVE_TYPE="zip"
else
    echo -e "${{RED}}✗${{NC}} Неизвестный формат архива"
    rm -f "$TEMP_ARCHIVE"
    exit 1
fi

echo -e "${{GREEN}}✓${{NC}} Скачано ($ARCHIVE_TYPE)"

# Для обновления - отложим распаковку до после очистки
if [ "$IS_UPDATE" = true ]; then
    echo -e "${{YELLOW}}📦 Архив готов к распаковке${{NC}}"
else
    # Для новой установки - распаковываем сразу
    echo -e "${{YELLOW}}📦 Распаковка...${{NC}}"
fi

# Функция распаковки
unpack_archive() {{
    if [ "$ARCHIVE_TYPE" = "tar.gz" ]; then
        # Распаковка tar.gz
        if tar -xzf "$TEMP_ARCHIVE" 2>&1 | grep -v "Ignoring unknown" > /dev/null; then
            # Проверяем, не создалась ли вложенная папка проекта
            # Это происходит когда архив содержит папку проекта, а мы уже в директории проекта
            if [ -d "remnawave-shopbot" ] && [ -f "remnawave-shopbot/docker-compose.yml" ]; then
                shopt -s dotglob
                mv remnawave-shopbot/* . 2>/dev/null || true
                shopt -u dotglob
                rm -rf remnawave-shopbot
            elif [ -d "3xui-shopbot" ] && [ -f "3xui-shopbot/docker-compose.yml" ]; then
                shopt -s dotglob
                mv 3xui-shopbot/* . 2>/dev/null || true
                shopt -u dotglob
                rm -rf 3xui-shopbot
            fi
            
            # Проверяем что docker-compose.yml на месте
            if [ -f "docker-compose.yml" ]; then
                echo -e "${{GREEN}}✓${{NC}} Распаковано"
            else
                echo -e "${{RED}}✗${{NC}} docker-compose.yml не найден после распаковки"
                rm -f "$TEMP_ARCHIVE"
                exit 1
            fi
        else
            TAR_EXIT=$?
            if [ $TAR_EXIT -eq 0 ]; then
                echo -e "${{GREEN}}✓${{NC}} Распаковано"
            else
                echo -e "${{RED}}✗${{NC}} Ошибка распаковки"
                rm -f "$TEMP_ARCHIVE"
                exit 1
            fi
        fi
    elif [ "$ARCHIVE_TYPE" = "zip" ]; then
        # Проверяем наличие unzip
        if ! command -v unzip &> /dev/null; then
            echo -e "${{YELLOW}}⚙️  Установка unzip...${{NC}}"
            
            # Ждем освобождения apt lock
            while $SUDO fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || $SUDO fuser /var/lib/apt/lists/lock >/dev/null 2>&1; do
                echo -e "${{YELLOW}}⏳ Ожидание освобождения apt...${{NC}}"
                sleep 2
            done
            
            export DEBIAN_FRONTEND=noninteractive
            export DEBCONF_NONINTERACTIVE_SEEN=true
            
            $SUDO apt-get update -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold"
            $SUDO apt-get install -y --no-install-recommends -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" unzip
            
            unset DEBIAN_FRONTEND
            unset DEBCONF_NONINTERACTIVE_SEEN
            echo -e "${{GREEN}}✓${{NC}} unzip установлен"
        fi
        
        # Распаковка zip
        unzip -q -o "$TEMP_ARCHIVE" > /dev/null 2>&1
        
        if [ $? -eq 0 ]; then
            # Проверяем, не создалась ли вложенная папка проекта
            # Это происходит когда архив содержит папку проекта, а мы уже в директории проекта
            if [ -d "remnawave-shopbot" ] && [ -f "remnawave-shopbot/docker-compose.yml" ]; then
                shopt -s dotglob
                mv remnawave-shopbot/* . 2>/dev/null || true
                shopt -u dotglob
                rm -rf remnawave-shopbot
            elif [ -d "3xui-shopbot" ] && [ -f "3xui-shopbot/docker-compose.yml" ]; then
                shopt -s dotglob
                mv 3xui-shopbot/* . 2>/dev/null || true
                shopt -u dotglob
                rm -rf 3xui-shopbot
            fi
            
            # Проверяем что docker-compose.yml на месте
            if [ -f "docker-compose.yml" ]; then
                echo -e "${{GREEN}}✓${{NC}} Распаковано"
            else
                echo -e "${{RED}}✗${{NC}} docker-compose.yml не найден после распаковки"
                rm -f "$TEMP_ARCHIVE"
                exit 1
            fi
        else
            echo -e "${{RED}}✗${{NC}} Ошибка распаковки"
            rm -f "$TEMP_ARCHIVE"
            exit 1
        fi
    fi
}}

# Для новой установки - распаковываем сразу
if [ "$IS_NEW_INSTALL" = true ]; then
    unpack_archive
    # Удаляем временный архив
    rm -f "$TEMP_ARCHIVE"
fi

# Полная установка для новых серверов
if [ "$IS_NEW_INSTALL" = true ]; then
    echo ""
    echo "════════════════════════════════════════════════════════"
    echo -e "${{YELLOW}}🔧 Настройка веб-сервера${{NC}}"
    echo "════════════════════════════════════════════════════════"
    echo ""
    
    # Установка пакетов
    echo -e "${{YELLOW}}📦 Установка пакетов...${{NC}}"
    
    # Ждем освобождения apt lock
    while $SUDO fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || $SUDO fuser /var/lib/apt/lists/lock >/dev/null 2>&1; do
        echo -e "${{YELLOW}}⏳ Ожидание освобождения apt...${{NC}}"
        sleep 2
    done
    
    export DEBIAN_FRONTEND=noninteractive
    export DEBCONF_NONINTERACTIVE_SEEN=true
    
    $SUDO apt-get update -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold"
    $SUDO apt-get install -y --no-install-recommends -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" nginx certbot python3-certbot-nginx
    
    unset DEBIAN_FRONTEND
    unset DEBCONF_NONINTERACTIVE_SEEN
    echo -e "${{GREEN}}✓${{NC}} Пакеты установлены"
    
    # Запуск сервисов
    $SUDO systemctl enable nginx > /dev/null 2>&1
    $SUDO systemctl start nginx > /dev/null 2>&1
    
    # Запрос домена
    echo ""
    echo -e "${{YELLOW}}🌐 Настройка домена и SSL${{NC}}"
    echo ""
    read -p "Введите ваш домен (например, shop.example.com): " DOMAIN < /dev/tty
    
    if [ -z "$DOMAIN" ]; then
        echo -e "${{RED}}✗${{NC}} Домен обязателен!"
        exit 1
    fi
    
    # Очистка домена
    DOMAIN=$(echo "$DOMAIN" | sed -e 's%^https\\?://%%' -e 's%/.*$%%' | tr '[:upper:]' '[:lower:]')
    echo ""
    
    read -p "Введите email для Let's Encrypt: " EMAIL < /dev/tty
    
    if [ -z "$EMAIL" ]; then
        echo -e "${{RED}}✗${{NC}} Email обязателен!"
        exit 1
    fi
    echo ""
    
    # Получение SSL сертификата
    echo ""
    echo -e "${{YELLOW}}🔒 Получение SSL сертификата...${{NC}}"
    
    if [ -d "/etc/letsencrypt/live/$DOMAIN" ]; then
        echo -e "${{GREEN}}✓${{NC}} Сертификат уже существует"
    else
        $SUDO certbot certonly --nginx -d "$DOMAIN" --email "$EMAIL" --agree-tos --non-interactive
        if [ $? -eq 0 ]; then
            echo -e "${{GREEN}}✓${{NC}} Сертификат получен"
        else
            echo -e "${{RED}}✗${{NC}} Не удалось получить сертификат"
            echo "Продолжаем без SSL..."
        fi
    fi
    
    # Выбор порта
    echo ""
    read -p "Какой порт использовать? (443 или 8443, по умолчанию 8443): " PORT < /dev/tty
    PORT=${{PORT:-8443}}
    echo ""
    
    # Настройка Nginx
    echo ""
    echo -e "${{YELLOW}}⚙️  Настройка Nginx...${{NC}}"
    
    # Динамическое имя конфига в зависимости от типа проекта
    NGINX_CONF="/etc/nginx/sites-available/$PROJECT_TYPE.conf"
    
    # Удаляем старый конфиг с другим именем, если есть
    if [ "$PROJECT_TYPE" = "3xui-shopbot" ]; then
        $SUDO rm -f /etc/nginx/sites-available/remnawave-shopbot.conf
        $SUDO rm -f /etc/nginx/sites-enabled/remnawave-shopbot.conf
    else
        $SUDO rm -f /etc/nginx/sites-available/3xui-shopbot.conf
        $SUDO rm -f /etc/nginx/sites-enabled/3xui-shopbot.conf
    fi
    
    $SUDO tee "$NGINX_CONF" > /dev/null << 'NGINXEOF'
server {{
    listen PORT_PLACEHOLDER ssl http2;
    listen [::]:PORT_PLACEHOLDER ssl http2;
    server_name DOMAIN_PLACEHOLDER;

    ssl_certificate /etc/letsencrypt/live/DOMAIN_PLACEHOLDER/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/DOMAIN_PLACEHOLDER/privkey.pem;
    
    location / {{
        proxy_pass http://127.0.0.1:1488;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Port $server_port;
    }}
}}
NGINXEOF
    
    # Заменяем плейсхолдеры
    $SUDO sed -i "s/PORT_PLACEHOLDER/$PORT/g" "$NGINX_CONF"
    $SUDO sed -i "s/DOMAIN_PLACEHOLDER/$DOMAIN/g" "$NGINX_CONF"
    
    # Активация конфига
    $SUDO rm -f /etc/nginx/sites-enabled/default
    $SUDO ln -sf "$NGINX_CONF" /etc/nginx/sites-enabled/
    
    # Проверка и перезагрузка
    if $SUDO nginx -t > /dev/null 2>&1; then
        $SUDO systemctl reload nginx
        echo -e "${{GREEN}}✓${{NC}} Nginx настроен"
    else
        echo -e "${{RED}}✗${{NC}} Ошибка в конфигурации Nginx"
        $SUDO nginx -t
    fi
    
    # Открытие портов в UFW (если активен)
    if command -v ufw > /dev/null && $SUDO ufw status | grep -q "Status: active"; then
        echo ""
        echo -e "${{YELLOW}}🔥 Открытие портов в firewall...${{NC}}"
        $SUDO ufw allow 80/tcp > /dev/null 2>&1
        $SUDO ufw allow 443/tcp > /dev/null 2>&1
        $SUDO ufw allow 1488/tcp > /dev/null 2>&1
        $SUDO ufw allow 8443/tcp > /dev/null 2>&1
        echo -e "${{GREEN}}✓${{NC}} Порты открыты (80, 443, 1488, 8443)"
    fi
fi

# Остановка контейнеров
if [ "$IS_UPDATE" = true ]; then
    echo ""
    echo -e "${{YELLOW}}🛑 Остановка...${{NC}}"
    
    # При миграции - останавливаем старый контейнер
    if [ "$IS_MIGRATION" = true ]; then
        if [ "$PROJECT_TYPE" = "remnawave-shopbot" ] && $SUDO docker ps -a | grep -q "3xui-shopbot"; then
            echo -e "${{YELLOW}}Остановка старого контейнера 3xui-shopbot...${{NC}}"
            $SUDO docker stop 3xui-shopbot > /dev/null 2>&1 || true
            $SUDO docker rm 3xui-shopbot > /dev/null 2>&1 || true
        elif [ "$PROJECT_TYPE" = "3xui-shopbot" ] && $SUDO docker ps -a | grep -q "remnawave-shopbot"; then
            echo -e "${{YELLOW}}Остановка старого контейнера remnawave-shopbot...${{NC}}"
            $SUDO docker stop remnawave-shopbot > /dev/null 2>&1 || true
            $SUDO docker rm remnawave-shopbot > /dev/null 2>&1 || true
        fi
    fi
    
    if [ -f "docker-compose.yml" ]; then
        $SUDO docker-compose down > /dev/null 2>&1 || true
        echo -e "${{GREEN}}✓${{NC}} Остановлено"
    fi
    
    # ПОСЛЕ остановки контейнера - очистка старых файлов
    echo ""
    echo -e "${{YELLOW}}🗑️  Очистка старых файлов проекта...${{NC}}"
    
    # Удаляем код проекта (сохраняем только БД и данные)
    rm -rf src tools docs __pycache__ *.egg-info 2>/dev/null || true
    
    # Удаляем конфигурационные файлы проекта (они будут перезаписаны)
    rm -f Dockerfile pyproject.toml VERSION README.md LICENSE *.sh *.py 2>/dev/null || true
    
    # Сохраняем:
    # - users.db (база данных)
    # - data/ (данные, обновления, бэкапы)
    # - .license/ (лицензии)
    # - .env (переменные окружения)
    # - docker-compose.yml (будет перезаписан)
    
    echo -e "${{GREEN}}✓${{NC}} Старые файлы удалены (БД и данные сохранены)"
    
    # Теперь распаковываем новые файлы
    echo ""
    echo -e "${{YELLOW}}📦 Распаковка новых файлов...${{NC}}"
    unpack_archive
    
    # Удаляем временный архив после распаковки
    rm -f "$TEMP_ARCHIVE"
    echo -e "${{GREEN}}✓${{NC}} Новые файлы установлены"
fi

# Настройка режима клиента (для ВСЕХ установок - и новых, и обновлений)
echo ""
echo -e "${{YELLOW}}⚙️  Настройка режима клиента...${{NC}}"

if [ -f "docker-compose.yml" ]; then
    # Заменяем LICENSE_SERVER_MODE на false (для всех вариантов написания)
    if grep -q "LICENSE_SERVER_MODE" docker-compose.yml; then
        sed -i 's/LICENSE_SERVER_MODE=true/LICENSE_SERVER_MODE=false/gi' docker-compose.yml
        sed -i 's/LICENSE_SERVER_MODE=TRUE/LICENSE_SERVER_MODE=false/gi' docker-compose.yml
        sed -i 's/LICENSE_SERVER_MODE=True/LICENSE_SERVER_MODE=false/gi' docker-compose.yml
    else
        # Если переменной нет, добавляем её
        if grep -q "environment:" docker-compose.yml; then
            # Секция environment уже есть - добавляем в неё
            sed -i '/environment:/a\\      - LICENSE_SERVER_MODE=false' docker-compose.yml
        else
            # Секции environment нет - создаём
            sed -i '/container_name:/a\\    environment:\\n      - LICENSE_SERVER_MODE=false' docker-compose.yml
        fi
    fi
    echo -e "${{GREEN}}✓${{NC}} Режим клиента установлен (LICENSE_SERVER_MODE=false)"
else
    echo -e "${{RED}}✗${{NC}} docker-compose.yml не найден!"
    exit 1
fi

# Запуск
echo ""
echo -e "${{YELLOW}}🚀 Сборка и запуск (несколько минут)...${{NC}}"

# Определяем имя контейнера
CONTAINER_NAME="$PROJECT_TYPE"

# Принудительная пересборка образа без использования кэша
$SUDO docker-compose build --no-cache 2>&1 | grep -E "Building|Pulling|Step|Successfully" || true

echo -e "${{GREEN}}✓${{NC}} Контейнер пересобран"
echo ""
echo -e "${{YELLOW}}🚀 Запуск контейнера...${{NC}}"

# Запускаем контейнер
$SUDO docker-compose up -d 2>&1 | grep -E "Creating|Starting|Started|Recreating" || true

echo -e "${{GREEN}}✓${{NC}} Контейнер запущен"

# Ждем запуска контейнера
echo -e "${{YELLOW}}⏳ Ожидание запуска контейнера...${{NC}}"
sleep 5

# Проверяем статус контейнера (улучшенная проверка)
if $SUDO docker ps --filter "name=$CONTAINER_NAME" --filter "status=running" --format "{{{{.Names}}}}" 2>/dev/null | grep -q "$CONTAINER_NAME"; then
    echo -e "${{GREEN}}✓${{NC}} Запущено"
    
    # Для новой установки - инициализируем базу данных
    if [ "$IS_NEW_INSTALL" = true ]; then
        echo ""
        echo -e "${{YELLOW}}🗄️  Инициализация базы данных...${{NC}}"
        
        # Ждем запуска контейнера
        sleep 5
        
        # Проверяем наличие базы данных
        if $SUDO docker exec $CONTAINER_NAME test -f /app/project/users.db 2>/dev/null; then
            echo -e "${{GREEN}}✓${{NC}} База данных создана"
        else
            echo -e "${{YELLOW}}База данных инициализируется автоматически при первом запуске${{NC}}"
        fi
    fi
    
    echo ""
    echo "════════════════════════════════════════════════════════"
    echo -e "${{GREEN}}✅ Установка {version} завершена!${{NC}}"
    echo "════════════════════════════════════════════════════════"
    
    # Показываем установленную версию пакета
    echo ""
    echo -e "${{YELLOW}}📦 Установленная версия:${{NC}}"
    INSTALLED_VERSION=$($SUDO docker exec $CONTAINER_NAME pip show $PROJECT_TYPE 2>/dev/null | grep Version | cut -d' ' -f2 || echo "неизвестна")
    echo -e "  ${{CYAN}}$PROJECT_TYPE: $INSTALLED_VERSION${{NC}}"
    
    if [ "$IS_NEW_INSTALL" = true ] && [ -n "${{DOMAIN:-}}" ]; then
        echo ""
        echo -e "${{BOLD}}Веб-панель:${{NC}}"
        echo -e "  ${{CYAN}}https://$DOMAIN:${{PORT:-8443}}/login${{NC}}"
        echo ""
        echo -e "${{BOLD}}Данные для входа:${{NC}}"
        echo -e "  Логин:  ${{CYAN}}admin${{NC}}"
        echo -e "  Пароль: ${{CYAN}}admin${{NC}}"
        echo ""
        echo -e "${{YELLOW}}⚠️  Обязательно измените пароль после первого входа!${{NC}}"
    fi
    
    echo ""
    echo -e "${{YELLOW}}💡 Проверить логи:${{NC}} docker-compose logs -f"
else
    echo -e "${{RED}}✗${{NC}} Ошибка запуска"
    echo ""
    echo -e "${{YELLOW}}📋 Последние логи контейнера:${{NC}}"
    $SUDO docker-compose logs --tail=20 2>&1 || echo "Не удалось получить логи"
    echo ""
    echo -e "${{YELLOW}}💡 Попробуйте:${{NC}}"
    echo "  1. Проверить логи: docker-compose logs -f"
    echo "  2. Перезапустить: docker-compose down && docker-compose up -d --build"
    echo "  3. Проверить порты: netstat -tulpn | grep -E ':(1488|8443|443)'"
    exit 1
fi
"""
            
            response = Response(script_content, mimetype='text/plain')
            response.headers['Content-Disposition'] = f'attachment; filename=install-{version}.sh'
            return response
            
        except Exception as e:
            logger.error(f"Ошибка генерации скрипта: {e}")
            return jsonify({'error': str(e)}), 500
    
    @flask_app.route('/admin/updates/delete', methods=['POST'])
    @login_required
    @license_server_required
    def delete_update():
        """Удаление версии обновления"""
        from shop_bot.data_manager.database import DB_FILE
        from pathlib import Path
        import sqlite3
        
        try:
            data = request.get_json()
            version = data.get('version')
            
            if not version:
                return jsonify({'success': False, 'message': 'Версия не указана'}), 400
            
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Получаем информацию о версии
            cursor.execute("""
                SELECT * FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            
            if not version_info:
                conn.close()
                return jsonify({'success': False, 'message': 'Версия не найдена'}), 404
            
            version_data = dict(version_info)
            
            # Удаляем файл
            if version_data.get('file_path'):
                file_path = Path(version_data['file_path'])
                file_path.unlink(missing_ok=True)
            
            # Удаляем из базы
            cursor.execute("""
                DELETE FROM update_versions WHERE version = ?
            """, (version,))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': 'Версия удалена'
            })
            
        except Exception as e:
            logger.error(f"Ошибка удаления версии: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/updates/analyze/<version>', methods=['POST'])
    @login_required
    @license_server_required
    def analyze_update(version: str):
        """Анализ изменений в обновлении"""
        from shop_bot.data_manager.database import DB_FILE
        from shop_bot.update_applier import update_applier
        from pathlib import Path
        import sqlite3
        
        try:
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            conn.close()
            
            if not version_info:
                return jsonify({'success': False, 'message': 'Версия не найдена'}), 404
            
            version_data = dict(version_info)
            
            if not version_data.get('file_path'):
                return jsonify({'success': False, 'message': 'Файл обновления не найден'}), 404
            
            file_path = Path(version_data['file_path'])
            if not file_path.exists():
                return jsonify({'success': False, 'message': 'Файл обновления отсутствует'}), 404
            
            # Анализируем архив
            success, analysis = update_applier.analyze_archive(file_path)
            
            if not success:
                return jsonify({
                    'success': False,
                    'message': 'Ошибка анализа архива',
                    'error': analysis.get('error')
                }), 500
            
            return jsonify({
                'success': True,
                'analysis': analysis,
                'version': version
            })
            
        except Exception as e:
            logger.error(f"Ошибка анализа обновления: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/updates/diff', methods=['POST'])
    @login_required
    @license_server_required
    def get_file_diff():
        """Получить diff для конкретного файла"""
        from shop_bot.data_manager.database import DB_FILE
        from shop_bot.update_applier import update_applier
        from pathlib import Path
        import sqlite3
        
        try:
            data = request.get_json()
            version = data.get('version')
            file_path = data.get('file_path')
            
            if not version or not file_path:
                return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400
            
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            conn.close()
            
            if not version_info:
                return jsonify({'success': False, 'message': 'Версия не найдена'}), 404
            
            version_data = dict(version_info)
            archive_path = Path(version_data['file_path'])
            
            # Получаем diff
            diff_text = update_applier.get_file_diff(file_path, archive_path)
            
            if diff_text is None:
                return jsonify({
                    'success': False,
                    'message': 'Не удалось получить diff'
                }), 500
            
            return jsonify({
                'success': True,
                'diff': diff_text,
                'file_path': file_path
            })
            
        except Exception as e:
            logger.error(f"Ошибка получения diff: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500
    
    @flask_app.route('/admin/updates/apply/<version>', methods=['POST'])
    @login_required
    @license_server_required
    def apply_update(version: str):
        """Применить обновление"""
        from shop_bot.data_manager.database import DB_FILE
        from shop_bot.update_applier import update_applier
        from pathlib import Path
        import sqlite3
        
        try:
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT * FROM update_versions WHERE version = ?
            """, (version,))
            
            version_info = cursor.fetchone()
            conn.close()
            
            if not version_info:
                return jsonify({'success': False, 'message': 'Версия не найдена'}), 404
            
            version_data = dict(version_info)
            file_path = Path(version_data['file_path'])
            
            if not file_path.exists():
                return jsonify({'success': False, 'message': 'Файл обновления не найден'}), 404
            
            # Сначала анализируем
            success, analysis = update_applier.analyze_archive(file_path)
            if not success:
                return jsonify({
                    'success': False,
                    'message': 'Ошибка анализа архива'
                }), 500
            
            # Применяем обновление
            success, message, applied_files = update_applier.apply_update(file_path, analysis)
            
            if success:
                # Обновляем VERSION файл
                version_file = update_applier.project_root / 'VERSION'
                version_file.write_text(version)
                
                return jsonify({
                    'success': True,
                    'message': message,
                    'applied_files': applied_files,
                    'stats': {
                        'new_files': len(analysis['new_files']),
                        'modified_files': len(analysis['modified_files']),
                        'total_applied': len(applied_files)
                    }
                })
            else:
                return jsonify({
                    'success': False,
                    'message': message
                }), 500
            
        except Exception as e:
            logger.error(f"Ошибка применения обновления: {e}")
            return jsonify({
                'success': False,
                'message': f'Ошибка: {str(e)}'
            }), 500

    return flask_app



