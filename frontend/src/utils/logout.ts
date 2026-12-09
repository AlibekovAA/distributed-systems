import { AuthService } from '../services/authService.js';

let initialized = false;

export function initializeLogout(): void {
    if (initialized) return;
    initialized = true;

    document.addEventListener('click', (event) => {
        const target = event.target;
        if (!(target instanceof Element) || !target.closest('#logoutBtn')) return;

        event.preventDefault();
        AuthService.clearSession();
        window.location.replace('/');
    });
}
