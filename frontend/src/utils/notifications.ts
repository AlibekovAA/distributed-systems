type NotificationType = 'success' | 'error' | 'warning' | 'info';

interface NotificationOptions {
    message: string;
    type: NotificationType;
    duration?: number;
}

interface QueuedNotification {
    message: string;
    type: NotificationType;
    duration?: number;
}

const ICONS: Record<NotificationType, string> = {
    success: '✓',
    error: '✕',
    warning: '⚠',
    info: 'ℹ'
};

class NotificationManager {
    private static readonly STORAGE_KEY = 'lumina_notification';
    private static container: HTMLDivElement | null = null;
    private static readonly activeNotifications = new Set<string>();

    private static createContainer(): HTMLDivElement {
        const container = document.createElement('div');
        container.className = 'notification-container';
        document.body.appendChild(container);
        return (this.container = container);
    }

    private static getContainer(): HTMLDivElement {
        return this.container ?? this.createContainer();
    }

    static show({ message, type, duration = 3000 }: NotificationOptions): void {
        const key = `${type}:${message}`;
        if (this.activeNotifications.has(key)) return;

        this.activeNotifications.add(key);
        const container = this.getContainer();
        const notification = document.createElement('div');
        notification.className = `notification notification-${type}`;
        notification.setAttribute('role', type === 'error' ? 'alert' : 'status');
        notification.setAttribute('aria-live', type === 'error' ? 'assertive' : 'polite');

        const content = document.createElement('div');
        content.className = 'notification-content';
        const icon = document.createElement('span');
        icon.className = 'notification-icon';
        icon.textContent = ICONS[type];
        const messageElement = document.createElement('span');
        messageElement.className = 'notification-message';
        messageElement.textContent = message;
        content.append(icon, messageElement);

        const closeButton = document.createElement('button');
        closeButton.className = 'notification-close';
        closeButton.type = 'button';
        closeButton.setAttribute('aria-label', 'Dismiss notification');
        closeButton.textContent = '×';
        notification.append(content, closeButton);

        let removalTimer: number | null = null;
        const remove = (): void => {
            if (removalTimer !== null) window.clearTimeout(removalTimer);
            notification.classList.remove('show');
            window.setTimeout(() => {
                notification.remove();
                this.activeNotifications.delete(key);
            }, 300);
        };
        closeButton.addEventListener('click', remove, { once: true });

        container.appendChild(notification);
        requestAnimationFrame(() => notification.classList.add('show'));
        removalTimer = window.setTimeout(remove, duration);
    }

    static queueForNextPage(message: string, type: NotificationType, duration?: number): void {
        const notification: QueuedNotification = { message, type, duration };
        sessionStorage.setItem(this.STORAGE_KEY, JSON.stringify(notification));
    }

    static restoreQueued(): void {
        const stored = sessionStorage.getItem(this.STORAGE_KEY);
        if (!stored) return;

        sessionStorage.removeItem(this.STORAGE_KEY);
        try {
            const notification = JSON.parse(stored) as QueuedNotification;
            if (notification.message && notification.type in ICONS) this.show(notification);
        } catch {
            return;
        }
    }

    static success(message: string, duration?: number) {
        this.show({ message, type: 'success', duration });
    }

    static error(message: string, duration?: number) {
        this.show({ message, type: 'error', duration });
    }

    static warning(message: string, duration?: number) {
        this.show({ message, type: 'warning', duration });
    }

    static info(message: string, duration?: number) {
        this.show({ message, type: 'info', duration });
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => NotificationManager.restoreQueued(), { once: true });
} else {
    NotificationManager.restoreQueued();
}

export default NotificationManager;
