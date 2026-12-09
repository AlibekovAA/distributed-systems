import { AuthService, PreferenceCheck } from '../services/authService.js';

export type GuardMode = 'protected' | 'onboarding';

const LOGIN_PATH = '/';
const ONBOARDING_PATH = '/pages/onboarding/index.html';
const PROFILE_PATH = '/pages/profile/index.html';

let preferenceCheckPromise: Promise<PreferenceCheck> | null = null;
const guardPromises = new Map<GuardMode, Promise<PreferenceCheck | null>>();

function revealRoute(): void {
    document.body.classList.remove('route-pending');
}

function redirect(path: string): null {
    window.location.replace(path);
    return null;
}

function renderGuardError(): void {
    const main = document.querySelector('main');
    if (!main) {
        revealRoute();
        return;
    }

    const panel = document.createElement('section');
    panel.className = 'state-panel route-guard-error';
    panel.setAttribute('role', 'alert');
    panel.innerHTML = `
        <span class="state-icon" aria-hidden="true">!</span>
        <h1>We couldn't verify your account</h1>
        <p>Your page is still protected. Check your connection and try again.</p>
        <button class="btn retry-btn" type="button">Try again</button>
    `;
    panel.querySelector('button')?.addEventListener('click', () => window.location.reload(), { once: true });
    main.replaceChildren(panel);
    revealRoute();
}

function checkPreferences(): Promise<PreferenceCheck> {
    preferenceCheckPromise ??= AuthService.checkPreferences();
    return preferenceCheckPromise;
}

async function evaluateGuard(mode: GuardMode): Promise<PreferenceCheck | null> {
    if (!localStorage.getItem('access_token')?.trim()) return redirect(LOGIN_PATH);

    try {
        const preferences = await checkPreferences();
        if (mode === 'protected' && !preferences.has_preferences) return redirect(ONBOARDING_PATH);
        if (mode === 'onboarding' && preferences.has_preferences) return redirect(PROFILE_PATH);
        revealRoute();
        return preferences;
    } catch {
        if (!localStorage.getItem('access_token')?.trim()) return null;
        renderGuardError();
        return null;
    }
}

export function authGuard(mode: GuardMode = 'protected'): Promise<PreferenceCheck | null> {
    const existingGuard = guardPromises.get(mode);
    if (existingGuard) return existingGuard;

    const guard = evaluateGuard(mode);
    guardPromises.set(mode, guard);
    return guard;
}

window.addEventListener('pageshow', (event) => {
    if (event.persisted && !localStorage.getItem('access_token')?.trim()) redirect(LOGIN_PATH);
});
