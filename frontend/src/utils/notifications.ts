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

interface ActiveNotification {
    notification: HTMLDivElement;
    messageElement: HTMLSpanElement;
    count: number;
    resetTimer: (duration: number) => void;
    dismiss: (immediate?: boolean) => void;
}

const MAX_VISIBLE_NOTIFICATIONS = 3;

const ICONS: Record<NotificationType, string> = {
    success: '✓',
    error: '✕',
    warning: '⚠',
    info: 'ℹ',
};

class NotificationManager {
    private static readonly STORAGE_KEY = 'lumina_notification';
    private static container: HTMLDivElement | null = null;
    private static readonly activeNotifications = new Map<string, ActiveNotification>();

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
        const existing = this.activeNotifications.get(key);
        const container = this.getContainer();
        if (existing) {
            existing.count += 1;
            existing.messageElement.textContent = `${message} ×${existing.count}`;
            existing.resetTimer(duration);
            container.appendChild(existing.notification);
            this.activeNotifications.delete(key);
            this.activeNotifications.set(key, existing);
            return;
        }

        if (this.activeNotifications.size >= MAX_VISIBLE_NOTIFICATIONS) {
            this.activeNotifications.values().next().value?.dismiss(true);
        }
        const notification = document.createElement('div');
        notification.className = `notification notification-${type}`;
        notification.setAttribute('role', type === 'error' ? 'alert' : 'status');
        notification.setAttribute('aria-live', type === 'error' ? 'assertive' : 'polite');
        notification.setAttribute('aria-atomic', 'true');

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
        const remove = (immediate = false): void => {
            if (removalTimer !== null) {
                window.clearTimeout(removalTimer);
                removalTimer = null;
            }
            this.activeNotifications.delete(key);
            if (immediate) {
                notification.remove();
                return;
            }
            notification.classList.remove('show');
            window.setTimeout(() => notification.remove(), 300);
        };
        const resetTimer = (time: number): void => {
            if (removalTimer !== null) window.clearTimeout(removalTimer);
            removalTimer = window.setTimeout(remove, time);
        };
        closeButton.addEventListener('click', () => remove(), { once: true });

        container.appendChild(notification);
        this.activeNotifications.set(key, { notification, messageElement, count: 1, resetTimer, dismiss: remove });
        requestAnimationFrame(() => notification.classList.add('show'));
        resetTimer(duration);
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
