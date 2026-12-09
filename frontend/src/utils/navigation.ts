import { syncThemeControls } from './theme.js';
import { AuthService } from '../services/authService.js';
import { BALANCE_REFRESH_EVENT, BALANCE_UPDATED_EVENT } from './balance.js';
import { formatCurrency } from './currency.js';
import { authGuard } from './authGuard.js';

interface NavigationItem {
    label: string;
    href: string;
    path: string;
    icon: string;
}

const navigationItems: NavigationItem[] = [
    {
        label: 'Catalog',
        href: '/pages/catalog/index.html',
        path: '/pages/catalog/',
        icon: '<path d="M4 8.5 6 4h12l2 4.5M5 9v10h14V9M9 19v-5h6v5"/>',
    },
    {
        label: 'Cart',
        href: '/pages/cart/index.html',
        path: '/pages/cart/',
        icon: '<path d="M3 4h2l2.4 10.5h10.2L20 7H6"/><circle cx="9" cy="19" r="1.25"/><circle cx="17" cy="19" r="1.25"/>',
    },
    {
        label: 'History',
        href: '/pages/history/index.html',
        path: '/pages/history/',
        icon: '<path d="M5 5.5A8 8 0 1 1 4 14M5 5.5V10h4.5M12 8v4l2.75 1.75"/>',
    },
    {
        label: 'Profile',
        href: '/pages/profile/index.html',
        path: '/pages/profile/',
        icon: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    },
];

function icon(content: string): string {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">${content}</svg>`;
}

function renderBalance(balance: number): void {
    const balanceElement = document.querySelector<HTMLElement>('.menu-balance');
    const valueElement = balanceElement?.querySelector<HTMLElement>('.menu-balance-value');
    if (!balanceElement || !valueElement) return;

    const formattedBalance = formatCurrency(balance);
    valueElement.textContent = formattedBalance;
    balanceElement.setAttribute('aria-label', `Balance: ${formattedBalance}`);
    balanceElement.title = `Balance: ${formattedBalance}`;
    balanceElement.hidden = false;
}

async function refreshBalance(): Promise<void> {
    try {
        const profile = await AuthService.getProfile();
        renderBalance(profile.balance);
    } catch {
        const balanceElement = document.querySelector<HTMLElement>('.menu-balance');
        if (balanceElement) balanceElement.hidden = true;
    }
}

async function renderNavigation(): Promise<void> {
    if (!(await authGuard())) return;

    const navigation = document.querySelector<HTMLElement>('.side-menu');
    if (!navigation) return;

    const currentPath = window.location.pathname;
    const items = navigationItems
        .map(({ label, href, path, icon: iconContent }) => {
            const isActive = currentPath.includes(path);
            return `
            <a href="${href}" class="menu-item${isActive ? ' active' : ''}"${isActive ? ' aria-current="page"' : ''}>
                <span class="menu-icon">${icon(iconContent)}</span>
                <span class="menu-text">${label}</span>
            </a>
        `;
        })
        .join('');

    navigation.innerHTML = `
        <div class="menu-content">
            <a class="menu-brand" href="/pages/catalog/index.html" aria-label="LUMINA catalog">
                <span class="brand-mark" aria-hidden="true">L</span>
                <span class="brand-name">LUMINA</span>
            </a>
            <div class="menu-balance" role="status" aria-live="polite" aria-label="Loading balance" hidden>
                <span class="menu-balance-icon" aria-hidden="true">
                    ${icon('<path d="M4 7.5h15a1 1 0 0 1 1 1V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h10M16 12h4v4h-4a2 2 0 0 1 0-4Z"/>')}
                </span>
                <span class="menu-balance-value"></span>
            </div>
            <div class="menu-items-top">${items}</div>
            <div class="menu-items-bottom">
                <button class="menu-item menu-control theme-toggle" type="button" data-theme-toggle>
                    <span class="menu-icon theme-icon" aria-hidden="true">
                        ${icon('<path class="sun-path" d="M12 3v2M12 19v2M3 12h2M19 12h2M5.64 5.64l1.42 1.42M16.94 16.94l1.42 1.42M18.36 5.64l-1.42 1.42M7.06 16.94l-1.42 1.42"/><circle class="sun-path" cx="12" cy="12" r="3.5"/><path class="moon-path" d="M20 15.1A8 8 0 0 1 8.9 4a8 8 0 1 0 11.1 11.1Z"/>')}
                    </span>
                    <span class="menu-text">Theme</span>
                </button>
                <button id="logoutBtn" class="menu-item logout-item" type="button">
                    <span class="menu-icon">${icon('<path d="M10 4H5v16h5M14 8l4 4-4 4M8 12h10"/>')}</span>
                    <span class="menu-text">Sign out</span>
                </button>
            </div>
        </div>
    `;

    syncThemeControls();
    navigation.querySelector('.menu-item.active')?.addEventListener('click', (event) => event.preventDefault());
    if (!currentPath.includes('/pages/profile/')) void refreshBalance();
}

window.addEventListener(BALANCE_UPDATED_EVENT, (event) => {
    if (event instanceof CustomEvent && typeof event.detail === 'number') renderBalance(event.detail);
});
window.addEventListener(BALANCE_REFRESH_EVENT, () => void refreshBalance());

void renderNavigation();
