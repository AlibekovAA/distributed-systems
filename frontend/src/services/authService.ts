interface AuthResponse {
    access_token: string;
    token_type: string;
    refresh_token?: string;
}

interface UserData {
    email: string;
    password: string;
    name: string;
}

interface BalanceResponse {
    success: boolean;
    new_balance: number;
}

export interface Category {
    id: number;
    name: string;
}

export interface PreferenceCheck {
    has_preferences: boolean;
    categories?: Category[];
}

export interface Preference {
    category_id: number;
    score: number;
}

interface UserProfile {
    email: string;
    name: string;
    balance: number;
}

interface ApiErrorPayload {
    detail?: unknown;
}

type AuthenticationMode = 'none' | 'required';

interface RequestOptions extends RequestInit {
    authentication?: AuthenticationMode;
    retryAuthentication?: boolean;
}

export class AuthService {
    private static readonly BASE_URL = '/api/auth';
    private static readonly TOKEN_KEY = 'access_token';
    private static readonly REFRESH_TOKEN_KEY = 'refresh_token';
    private static readonly HEADERS_JSON = { 'Content-Type': 'application/json' };
    private static refreshPromise: Promise<string> | null = null;
    private static sessionVersion = 0;

    private static get token(): string | null {
        return localStorage.getItem(this.TOKEN_KEY);
    }

    private static set token(value: string | null) {
        if (value) {
            localStorage.setItem(this.TOKEN_KEY, value);
        } else {
            localStorage.removeItem(this.TOKEN_KEY);
        }
    }

    private static getAuthHeaders(authentication: AuthenticationMode): HeadersInit {
        return authentication === 'required' && this.token
            ? { ...this.HEADERS_JSON, Authorization: `Bearer ${this.token}` }
            : this.HEADERS_JSON;
    }

    static clearSession(): void {
        this.sessionVersion += 1;
        this.token = null;
        localStorage.removeItem(this.REFRESH_TOKEN_KEY);
    }

    private static getErrorMessage(url: string, status: number, payload: ApiErrorPayload): string {
        const detail = typeof payload.detail === 'string' ? payload.detail : '';
        if (url === '/login' && status === 401) return 'Incorrect email or password.';
        if (url === '/register' && status === 400 && detail === 'Email already registered') {
            return 'An account with this email already exists.';
        }

        const knownMessages = new Set([
            'Invalid old password',
            'Password must be at least 8 characters long',
            'Amount must be positive',
        ]);
        if (knownMessages.has(detail)) return detail;
        if (status >= 500) return 'The service is temporarily unavailable. Please try again.';
        return 'We could not complete your request. Please try again.';
    }

    private static async parseResponse(response: Response): Promise<unknown> {
        const contentType = response.headers.get('content-type') ?? '';
        if (!contentType.includes('application/json')) return null;
        try {
            return await response.json();
        } catch {
            return null;
        }
    }

    private static async refreshAccessToken(): Promise<string> {
        if (this.refreshPromise) return this.refreshPromise;

        const refreshToken = localStorage.getItem(this.REFRESH_TOKEN_KEY);
        if (!refreshToken) throw new Error('Your session has expired.');
        const sessionVersion = this.sessionVersion;

        const refreshPromise = (async () => {
            const response = await fetch(`${this.BASE_URL}/token/refresh`, {
                method: 'POST',
                headers: this.HEADERS_JSON,
                credentials: 'include',
                body: JSON.stringify({ refresh_token: refreshToken }),
            });
            const data = await this.parseResponse(response);
            if (!response.ok || !data || typeof data !== 'object' || !('access_token' in data)) {
                throw new Error('Your session has expired.');
            }
            if (sessionVersion !== this.sessionVersion) throw new Error('Your session has expired.');

            const accessToken = (data as AuthResponse).access_token;
            this.token = accessToken;
            return accessToken;
        })();
        this.refreshPromise = refreshPromise;

        try {
            return await refreshPromise;
        } finally {
            this.refreshPromise = null;
        }
    }

    private static expireSession(): never {
        this.clearSession();
        sessionStorage.setItem(
            'lumina_notification',
            JSON.stringify({
                message: 'Your session has expired. Please sign in again.',
                type: 'warning',
            }),
        );
        window.location.replace('/');
        throw new Error('Your session has expired.');
    }

    private static async request<T>(url: string, options: RequestOptions = {}): Promise<T> {
        const { authentication = 'required', retryAuthentication = true, ...fetchOptions } = options;
        let response: Response;
        try {
            response = await fetch(`${this.BASE_URL}${url}`, {
                ...fetchOptions,
                headers: { ...this.getAuthHeaders(authentication), ...(fetchOptions.headers || {}) },
                credentials: 'include',
            });
        } catch {
            throw new Error('We cannot reach the server. Check your connection and try again.');
        }

        const data = await this.parseResponse(response);
        if (response.status === 401 && authentication === 'required') {
            if (retryAuthentication) {
                try {
                    await this.refreshAccessToken();
                } catch {
                    return this.expireSession();
                }
                return this.request<T>(url, { ...options, retryAuthentication: false });
            }
            return this.expireSession();
        }
        if (!response.ok) {
            const payload = data && typeof data === 'object' ? (data as ApiErrorPayload) : {};
            throw new Error(this.getErrorMessage(url, response.status, payload));
        }
        return data as T;
    }

    private static validateUserData({ email, password, name }: UserData): void {
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error('Invalid email format');
        if (password.length < 8) throw new Error('Password must be at least 8 characters long');
        if (!name.trim()) throw new Error('Name is required');
    }

    static async register(userData: UserData): Promise<void> {
        this.validateUserData(userData);
        await this.request('/register', {
            method: 'POST',
            body: JSON.stringify(userData),
            authentication: 'none',
        });
    }

    static async login(email: string, password: string): Promise<AuthResponse> {
        const data = await this.request<AuthResponse>('/login', {
            method: 'POST',
            body: JSON.stringify({ email, password }),
            authentication: 'none',
        });
        this.sessionVersion += 1;
        this.token = data.access_token;
        if (data.refresh_token) {
            localStorage.setItem(this.REFRESH_TOKEN_KEY, data.refresh_token);
        } else {
            localStorage.removeItem(this.REFRESH_TOKEN_KEY);
        }
        return data;
    }

    static getProfile(): Promise<UserProfile> {
        return this.request('/profile');
    }

    static async changePassword(oldPassword: string, newPassword: string): Promise<void> {
        await this.request('/change-password', {
            method: 'POST',
            body: JSON.stringify({
                old_password: oldPassword,
                new_password: newPassword,
            }),
        });
    }

    static async addBalance(amount: number): Promise<BalanceResponse> {
        return this.request<BalanceResponse>('/add-balance', {
            method: 'POST',
            body: JSON.stringify({ amount }),
        });
    }

    static async checkPreferences(): Promise<PreferenceCheck> {
        return this.request<PreferenceCheck>('/preferences/check');
    }

    static async savePreferences(preferences: Preference[]): Promise<void> {
        await this.request('/preferences/save', {
            method: 'POST',
            body: JSON.stringify(preferences),
        });
    }
}
