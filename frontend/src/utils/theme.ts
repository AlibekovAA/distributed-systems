type Theme = 'light' | 'dark';

const STORAGE_KEY = 'marketplace-theme';
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');

function getStoredTheme(): Theme | null {
    const storedTheme = localStorage.getItem(STORAGE_KEY);
    return storedTheme === 'light' || storedTheme === 'dark' ? storedTheme : null;
}

function getSystemTheme(): Theme {
    return systemTheme.matches ? 'dark' : 'light';
}

function updateThemeControls(theme: Theme): void {
    document.querySelectorAll<HTMLButtonElement>('[data-theme-toggle]').forEach((button) => {
        const nextTheme = theme === 'dark' ? 'light' : 'dark';
        button.setAttribute('aria-label', `Use ${nextTheme} theme`);
        button.setAttribute('title', `Use ${nextTheme} theme`);
        button.setAttribute('aria-pressed', String(theme === 'dark'));
    });
}

export function syncThemeControls(): void {
    updateThemeControls(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
}

function applyTheme(theme: Theme): void {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    updateThemeControls(theme);
}

export function initializeTheme(): void {
    applyTheme(getStoredTheme() ?? getSystemTheme());

    document.addEventListener('click', (event) => {
        const target = event.target as HTMLElement | null;
        const button = target?.closest<HTMLButtonElement>('[data-theme-toggle]');
        if (!button) return;

        const nextTheme: Theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        localStorage.setItem(STORAGE_KEY, nextTheme);
        applyTheme(nextTheme);
    });

    systemTheme.addEventListener('change', () => {
        if (!getStoredTheme()) applyTheme(getSystemTheme());
    });
}

initializeTheme();
