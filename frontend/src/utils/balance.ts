export const BALANCE_UPDATED_EVENT = 'marketplace:balance-updated';
export const BALANCE_REFRESH_EVENT = 'marketplace:balance-refresh';

export function announceBalance(balance: number): void {
    window.dispatchEvent(new CustomEvent<number>(BALANCE_UPDATED_EVENT, { detail: balance }));
}

export function requestBalanceRefresh(): void {
    window.dispatchEvent(new Event(BALANCE_REFRESH_EVENT));
}
