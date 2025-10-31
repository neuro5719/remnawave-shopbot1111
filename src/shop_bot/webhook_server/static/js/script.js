// Modern Remnawave Admin Panel - JavaScript
// Complete redesign with modern functionality

document.addEventListener('DOMContentLoaded', function() {
    // Initialize all components
    initSidebar();
    initMobileMenu();
    initThemeToggle();
    initNotifications();
    initCharts();
    initAnimations();
    initTooltips();
    initModals();
    initForms();
});

// Sidebar functionality
function initSidebar() {
    const sidebar = document.getElementById('sidebar');
    const mobileToggle = document.getElementById('mobileMenuToggle');
    const sidebarToggle = document.getElementById('sidebarToggle');
    
    console.log('initSidebar called', { sidebar, mobileToggle, sidebarToggle });
    
    if (!sidebar) {
        console.error('Sidebar not found!');
        return;
    }
    
    // Определяем мобильное устройство
    const isMobile = () => window.innerWidth <= 1024;
    
    // Функция для переключения sidebar
    const toggleSidebarMenu = (e) => {
        e.preventDefault();
        e.stopPropagation();
        
        console.log('Toggle clicked! isMobile:', isMobile());
        
        if (isMobile()) {
            // На мобильных открываем/закрываем sidebar
            const isOpen = sidebar.classList.toggle('open');
            document.body.classList.toggle('menu-open', isOpen);
            
            console.log('Mobile: sidebar.open =', isOpen);
        } else {
            // На десктопе сворачиваем sidebar
            const isCollapsed = sidebar.classList.toggle('collapsed');
            document.body.classList.toggle('sidebar-collapsed', isCollapsed);
            console.log('Desktop: sidebar.collapsed =', isCollapsed);
        }
    };
    
    // Добавляем обработчики для обеих кнопок
    if (mobileToggle) {
        mobileToggle.addEventListener('click', toggleSidebarMenu);
        console.log('Mobile toggle handler attached');
    }
    
    if (sidebarToggle) {
        sidebarToggle.addEventListener('click', toggleSidebarMenu);
        console.log('Sidebar toggle handler attached');
    }
    
    // Закрываем sidebar при клике вне его на мобильных
    document.addEventListener('click', (e) => {
        if (isMobile() && sidebar.classList.contains('open')) {
            // Проверяем, что клик был не по sidebar и не по кнопкам toggle
            const clickedOutside = !sidebar.contains(e.target) && 
                                   (!mobileToggle || !mobileToggle.contains(e.target)) &&
                                   (!sidebarToggle || !sidebarToggle.contains(e.target));
            
            if (clickedOutside) {
                sidebar.classList.remove('open');
                document.body.classList.remove('menu-open');
            }
        }
    });
    
    // Инициализация при загрузке - убедиться, что на мобильных нет collapsed
    if (isMobile()) {
        sidebar.classList.remove('collapsed');
        document.body.classList.remove('sidebar-collapsed');
        console.log('Initial: Mobile device detected, removed collapsed state');
    } else {
        console.log('Initial: Desktop device detected');
    }
    
    // Обработка изменения размера окна
    let resizeTimer;
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
            if (!isMobile()) {
                // На десктопе закрываем мобильное меню
                sidebar.classList.remove('open');
                document.body.classList.remove('menu-open');
            } else {
                // На мобильных убираем collapsed состояние
                sidebar.classList.remove('collapsed');
                document.body.classList.remove('sidebar-collapsed');
            }
        }, 250);
    });
    
    // Touch events для свайпа (закрытие меню свайпом влево)
    let touchStartX = 0;
    let touchEndX = 0;
    
    sidebar.addEventListener('touchstart', (e) => {
        touchStartX = e.changedTouches[0].screenX;
    }, { passive: true });
    
    sidebar.addEventListener('touchend', (e) => {
        touchEndX = e.changedTouches[0].screenX;
        handleSwipe();
    }, { passive: true });
    
    function handleSwipe() {
        if (isMobile() && sidebar.classList.contains('open')) {
            const swipeDistance = touchEndX - touchStartX;
            // Если свайп влево на расстояние больше 50px
            if (swipeDistance < -50) {
                sidebar.classList.remove('open');
                document.body.classList.remove('menu-open');
            }
        }
    }
}

// Mobile menu functionality - handled by initSidebar()
function initMobileMenu() {
    // This function is now deprecated - all mobile menu logic is in initSidebar()
    console.log('initMobileMenu called - using initSidebar() instead');
    }

// Theme toggle functionality
function initThemeToggle() {
    const themeToggle = document.getElementById('themeToggle');
    
    if (themeToggle) {
        themeToggle.addEventListener('click', () => {
            const currentTheme = document.documentElement.getAttribute('data-theme');
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
            
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            
            // Update theme toggle icon
            updateThemeIcon(newTheme);
        });
    }
    
    // Load saved theme
    const savedTheme = localStorage.getItem('theme') || 'dark';
    document.documentElement.setAttribute('data-theme', savedTheme);
    updateThemeIcon(savedTheme);
}

function updateThemeIcon(theme) {
    const themeToggle = document.getElementById('themeToggle');
    if (themeToggle) {
        const icon = themeToggle.querySelector('svg');
        if (icon) {
            icon.innerHTML = theme === 'dark' 
                ? '<path d="M12 3v1m0 16v1m9-9h1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"/>'
                : '<path d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"/>';
        }
    }
}

// Notifications system
function initNotifications() {
    // Create notification container if it doesn't exist
    if (!document.getElementById('notificationContainer')) {
        const container = document.createElement('div');
        container.id = 'notificationContainer';
        container.className = 'notification-container';
        document.body.appendChild(container);
    }
}

function showNotification(message, type = 'info', duration = 5000) {
    const container = document.getElementById('notificationContainer');
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    
    const icons = {
        success: '<path d="M20 6L9 17l-5-5"/>',
        error: '<path d="M18 6L6 18M6 6l12 12"/>',
        warning: '<path d="M12 9v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>',
        info: '<path d="M12 16v-4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>'
    };
    
    notification.innerHTML = `
        <div class="notification-content">
            <div class="notification-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    ${icons[type] || icons.info}
                </svg>
            </div>
            <div class="notification-message">${message}</div>
            <button class="notification-close" onclick="this.parentElement.parentElement.remove()">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"/>
                    <line x1="6" y1="6" x2="18" y2="18"/>
                </svg>
            </button>
        </div>
    `;
    
    container.appendChild(notification);
    
    // Animate in
        setTimeout(() => {
        notification.classList.add('show');
    }, 100);
    
    // Auto remove
    setTimeout(() => {
        notification.classList.remove('show');
        setTimeout(() => {
            if (notification.parentElement) {
                notification.remove();
            }
        }, 300);
    }, duration);

    // Notify header dropdown about a new notification (without persistence)
    try {
        document.dispatchEvent(new CustomEvent('notification:new', { detail: { type, message } }));
    } catch(_) {}
}

// Charts initialization
function initCharts() {
    // Initialize any charts that might be present
    const chartElements = document.querySelectorAll('canvas');
    chartElements.forEach(canvas => {
        if (!canvas.chart) {
            // Chart will be initialized by specific page scripts
        }
    });
}

// Animations
function initAnimations() {
    // Intersection Observer for scroll animations
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('animate-in');
            }
        });
    }, {
        threshold: 0.1,
        rootMargin: '0px 0px -50px 0px'
    });
    
    // Observe all elements with animation classes
    document.querySelectorAll('.animate-fade-in-up, .animate-fade-in-left, .animate-fade-in-right').forEach(el => {
        observer.observe(el);
    });
}

// Tooltips
function initTooltips() {
    const tooltipElements = document.querySelectorAll('[data-tooltip]');
    
    tooltipElements.forEach(element => {
        element.addEventListener('mouseenter', showTooltip);
        element.addEventListener('mouseleave', hideTooltip);
    });
}

function showTooltip(e) {
    const text = e.target.getAttribute('data-tooltip');
    if (!text) return;
    
    const tooltip = document.createElement('div');
    tooltip.className = 'tooltip';
    tooltip.textContent = text;
    tooltip.id = 'tooltip';
    
    document.body.appendChild(tooltip);
    
    const rect = e.target.getBoundingClientRect();
    tooltip.style.left = rect.left + (rect.width / 2) - (tooltip.offsetWidth / 2) + 'px';
    tooltip.style.top = rect.top - tooltip.offsetHeight - 8 + 'px';
    
    setTimeout(() => {
        tooltip.classList.add('show');
    }, 10);
}

function hideTooltip() {
    const tooltip = document.getElementById('tooltip');
    if (tooltip) {
        tooltip.classList.remove('show');
        setTimeout(() => {
            if (tooltip.parentElement) {
                tooltip.remove();
            }
        }, 200);
    }
}

// Modal functionality
function initModals() {
    const modalTriggers = document.querySelectorAll('[data-modal]');
    const modals = document.querySelectorAll('.modal-overlay');
    
    modalTriggers.forEach(trigger => {
        trigger.addEventListener('click', (e) => {
            e.preventDefault();
            const modalId = trigger.getAttribute('data-modal');
            const modal = document.getElementById(modalId);
            
            if (modal) {
                showModal(modal);
            }
        });
    });
    
    // Close modals on backdrop click
    modals.forEach(modal => {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) {
                hideModal(modal);
            }
        });
    });
    
    // Close modals on escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            const openModal = document.querySelector('.modal-overlay[style*="flex"]');
            if (openModal) {
                hideModal(openModal);
            }
        }
    });
}

function showModal(modal) {
    if (!modal) return;
    modal.style.display = 'flex';
    // ensure visibility animation kicks in
    modal.classList.add('show');
    document.body.classList.add('modal-open');
}

function hideModal(modal) {
    if (!modal) return;
    modal.classList.remove('show');
    // allow transition, then hide
            setTimeout(() => {
        modal.style.display = 'none';
    }, 200);
    document.body.classList.remove('modal-open');
}

// Form handling
function initForms() {
    const forms = document.querySelectorAll('form[data-ajax]');
    
    forms.forEach(form => {
        form.addEventListener('submit', async (e) => {
                e.preventDefault();
            
            const formData = new FormData(form);
            const url = form.action;
            const method = form.method || 'POST';
            
            try {
                const response = await apiRequest(url, {
                    method: method,
                    body: formData
                });
                
                if (response.success) {
                    showNotification(response.message || 'Операция выполнена успешно', 'success');
                    if (response.redirect) {
                        window.location.href = response.redirect;
                }
            } else {
                    showNotification(response.message || 'Операция не удалась', 'error');
                }
            } catch (error) {
                showNotification('Произошла ошибка. Попробуйте еще раз.', 'error');
            }
            });
        });

    // Initialize password toggle functionality
    initPasswordToggle();
}

// Password toggle functionality
function initPasswordToggle() {
    const toggleButtons = document.querySelectorAll('.toggle-password');
    
    toggleButtons.forEach(button => {
        // Remove old listeners to avoid duplicates
        const newButton = button.cloneNode(true);
        if (button.parentNode) {
            button.parentNode.replaceChild(newButton, button);
        }
        
        newButton.addEventListener('click', function(e) {
            e.preventDefault();
            e.stopPropagation();
            
            // Find the wrapper that contains both the button and input
            const wrapper = this.closest('.password-wrapper, .form-group, .mb-3');
            if (!wrapper) {
                // Fallback: try to find sibling input
                const prevElement = this.previousElementSibling;
                if (prevElement && (prevElement.type === 'password' || prevElement.type === 'text')) {
                    togglePasswordInput(prevElement, this);
                    return;
                }
                console.error('Password wrapper not found for toggle button');
                return;
            }
            
            const input = wrapper.querySelector('input[type="password"], input[type="text"]');
            if (!input) {
                console.error('Password input not found in wrapper');
                return;
            }
            
            togglePasswordInput(input, this);
        });
    });
}

// Helper function to toggle password visibility
function togglePasswordInput(input, button) {
    if (input.type === 'password') {
        input.type = 'text';
        button.innerHTML = '🙈';
        button.setAttribute('aria-label', 'Скрыть пароль');
    } else {
        input.type = 'password';
        button.innerHTML = '👁️';
        button.setAttribute('aria-label', 'Показать пароль');
    }
}

// Table functionality
function initTables() {
    const tables = document.querySelectorAll('table[data-sortable]');
    
    tables.forEach(table => {
        const headers = table.querySelectorAll('th[data-sort]');
        
        headers.forEach(header => {
            header.addEventListener('click', () => {
                const column = header.getAttribute('data-sort');
                const currentOrder = header.getAttribute('data-order') || 'asc';
                const newOrder = currentOrder === 'asc' ? 'desc' : 'asc';
                
                // Update all headers
                headers.forEach(h => {
                    h.removeAttribute('data-order');
                    h.classList.remove('sort-asc', 'sort-desc');
                });
                
                // Update current header
                header.setAttribute('data-order', newOrder);
                header.classList.add(`sort-${newOrder}`);
                
                // Sort table data
                sortTable(table, column, newOrder);
            });
        });
    });
}

function sortTable(table, column, order) {
    const tbody = table.querySelector('tbody');
    const rows = Array.from(tbody.querySelectorAll('tr'));
    
    rows.sort((a, b) => {
        const aVal = a.querySelector(`td[data-column="${column}"]`)?.textContent || '';
        const bVal = b.querySelector(`td[data-column="${column}"]`)?.textContent || '';
        
        if (order === 'asc') {
            return aVal.localeCompare(bVal);
        } else {
            return bVal.localeCompare(aVal);
        }
    });
    
    rows.forEach(row => tbody.appendChild(row));
}

// Search functionality
function initSearch() {
    const searchInputs = document.querySelectorAll('input[data-search]');
    
    searchInputs.forEach(input => {
        const target = input.getAttribute('data-search');
        const targetElement = document.querySelector(target);
        
        if (targetElement) {
            input.addEventListener('input', debounce((e) => {
                const query = e.target.value.toLowerCase();
                const items = targetElement.querySelectorAll('[data-searchable]');
                
                items.forEach(item => {
                    const text = item.textContent.toLowerCase();
                    const matches = text.includes(query);
                    item.style.display = matches ? '' : 'none';
                });
            }, 300));
        }
    });
}

// Pagination
function initPagination() {
    const paginationLinks = document.querySelectorAll('.pagination a');
    
    paginationLinks.forEach(link => {
        link.addEventListener('click', async (e) => {
            e.preventDefault();
            
            // Store current scroll position
            const currentScrollY = window.scrollY;
            
            const url = link.href;
            const target = link.getAttribute('data-target');
            
            if (target) {
                try {
                    const response = await fetch(url);
                    const html = await response.text();
                    
                    const targetElement = document.querySelector(target);
                    if (targetElement) {
                        targetElement.innerHTML = html;
                        // Restore scroll position after content update
                        window.scrollTo(0, currentScrollY);
                    }
                } catch (error) {
                    showNotification('Не удалось загрузить страницу', 'error');
                }
            } else {
                // For regular navigation, prevent scroll to top
                window.history.pushState(null, null, url);
                window.location.href = url;
                
                // Restore scroll position after navigation
                window.addEventListener('load', function() {
                    window.scrollTo(0, currentScrollY);
                }, { once: true });
            }
        });
    });
}

// Utility functions
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

function throttle(func, limit) {
    let inThrottle;
    return function() {
        const args = arguments;
        const context = this;
        if (!inThrottle) {
            func.apply(context, args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}

// API functions
async function apiRequest(url, options = {}) {
    const defaultOptions = {
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.getAttribute('content')
        }
    };
    
    const mergedOptions = { ...defaultOptions, ...options };
    
    try {
        const response = await fetch(url, mergedOptions);
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        return await response.json();
    } catch (error) {
        console.error('API request failed:', error);
        showNotification('Запрос не удался. Попробуйте еще раз.', 'error');
        throw error;
    }
}

// Initialize all components when DOM is ready
document.addEventListener('DOMContentLoaded', function() {
    initForms();
    initTables();
    initSearch();
    initPagination();
    initPasswordToggle();
    initBotControls();
    initSettingsForms();
    initEditButtons();
});

// Initialize edit buttons functionality
function initEditButtons() {
    // Handle edit buttons with data-action="edit"
    document.addEventListener('click', function(e) {
        if (e.target.matches('[data-action="edit"]')) {
            e.preventDefault();
            
            const editRow = e.target.closest('[data-edit-row]');
            if (!editRow) return;
            
            const editTarget = editRow.querySelector('[data-edit-target]');
            const editButton = editRow.querySelector('[data-action="edit"]');
            const saveButton = editRow.querySelector('[data-action="save"]');
            const cancelButton = editRow.querySelector('[data-action="cancel"]');
            
            if (editTarget && editButton && saveButton && cancelButton) {
                // Store original value for cancel functionality
                editTarget.setAttribute('data-original-value', editTarget.value);
                
                // Enable editing
                editTarget.removeAttribute('readonly');
                editTarget.focus();
                
                // Show/hide buttons
                editButton.classList.add('d-none');
                saveButton.classList.remove('d-none');
                cancelButton.classList.remove('d-none');
            }
        }
        
        // Handle cancel buttons with data-action="cancel"
        if (e.target.matches('[data-action="cancel"]')) {
            e.preventDefault();
            
            const editRow = e.target.closest('[data-edit-row]');
            if (!editRow) return;
            
            const editTarget = editRow.querySelector('[data-edit-target]');
            const editButton = editRow.querySelector('[data-action="edit"]');
            const saveButton = editRow.querySelector('[data-action="save"]');
            const cancelButton = editRow.querySelector('[data-action="cancel"]');
            
            if (editTarget && editButton && saveButton && cancelButton) {
                // Restore original value
                const originalValue = editTarget.getAttribute('data-original-value');
                if (originalValue !== null) {
                    editTarget.value = originalValue;
                }
                editTarget.setAttribute('readonly', 'readonly');
                
                // Show/hide buttons
                editButton.classList.remove('d-none');
                saveButton.classList.add('d-none');
                cancelButton.classList.add('d-none');
            }
        }
        
        // Handle save buttons with data-action="save"
        if (e.target.matches('[data-action="save"]')) {
            e.preventDefault();
            
            const editRow = e.target.closest('[data-edit-row]');
            if (!editRow) return;
            
            const form = editRow;
            const formData = new FormData(form);
            const action = form.getAttribute('action');
            
            if (action) {
                fetch(action, {
                    method: 'POST',
                    body: formData,
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest'
                    }
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        showNotification(data.message || 'Изменения успешно сохранены!', 'success');
                        
                        // Disable editing after successful save
                        const editTarget = editRow.querySelector('[data-edit-target]');
                        const editButton = editRow.querySelector('[data-action="edit"]');
                        const saveButton = editRow.querySelector('[data-action="save"]');
                        const cancelButton = editRow.querySelector('[data-action="cancel"]');
                        
                        if (editTarget && editButton && saveButton && cancelButton) {
                            editTarget.setAttribute('readonly', 'readonly');
                            editButton.classList.remove('d-none');
                            saveButton.classList.add('d-none');
                            cancelButton.classList.add('d-none');
                        }
                    } else {
                        showNotification(data.message || 'Ошибка при сохранении изменений', 'error');
                    }
                })
                .catch(error => {
                    console.error('Error:', error);
                    showNotification('Произошла ошибка при сохранении изменений', 'error');
                });
            }
        }
    });
}

// Initialize bot control forms
function initBotControls() {
    // Handle bot start forms
    const botStartForms = document.querySelectorAll('form[action*="start_both_bots_route"], form[action*="start_bot_route"], form[action*="start_support_bot_route"]');
    botStartForms.forEach(form => {
        form.addEventListener('submit', function(e) {
            e.preventDefault();
            
            const formData = new FormData(this);
            const action = this.getAttribute('action');
            
            fetch(action, {
                method: 'POST',
                body: formData,
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showNotification('Бот успешно запущен!', 'success');
                    // Reload page after a short delay to show updated status
                    setTimeout(() => {
                        window.location.reload();
                    }, 1500);
                } else {
                    showNotification(data.message || 'Ошибка при запуске бота', 'error');
                }
            })
            .catch(error => {
                console.error('Error:', error);
                showNotification('Произошла ошибка при запуске бота', 'error');
            });
        });
    });
    
    // Handle bot stop forms
    const botStopForms = document.querySelectorAll('form[action*="stop_both_bots_route"]');
    botStopForms.forEach(form => {
        form.addEventListener('submit', function(e) {
            e.preventDefault();
            
            const formData = new FormData(this);
            const action = this.getAttribute('action');
            
            fetch(action, {
                method: 'POST',
                body: formData,
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showNotification('Бот успешно остановлен!', 'success');
                    // Reload page after a short delay to show updated status
                    setTimeout(() => {
                        window.location.reload();
                    }, 1500);
                } else {
                    showNotification(data.message || 'Ошибка при остановке бота', 'error');
                }
            })
            .catch(error => {
                console.error('Error:', error);
                showNotification('Произошла ошибка при остановке бота', 'error');
            });
        });
    });
}

// Initialize settings forms
function initSettingsForms() {
    // NOTE: Main settings form (/settings) has its own advanced AJAX handler in settings.html template
    // We don't add a handler here to avoid conflicts
    
    // Handle support bot settings form (if exists on separate page)
    const supportSettingsForm = document.querySelector('form[action*="support-bot-settings"]');
    if (supportSettingsForm) {
        supportSettingsForm.addEventListener('submit', function(e) {
            e.preventDefault();
            
            const formData = new FormData(this);
            const action = this.getAttribute('action');
            
            fetch(action, {
                method: 'POST',
                body: formData,
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showNotification('Настройки поддержки успешно сохранены!', 'success');
                } else {
                    showNotification(data.message || 'Ошибка при сохранении настроек поддержки', 'error');
                }
            })
            .catch(error => {
                console.error('Error:', error);
                showNotification('Произошла ошибка при сохранении настроек поддержки', 'error');
            });
        });
    }
}

// Global functions for use in templates
window.showNotification = showNotification;
window.showModal = showModal;
window.hideModal = hideModal;
window.apiRequest = apiRequest;