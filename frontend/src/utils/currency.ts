const rubleFormatter = new Intl.NumberFormat('ru-RU', {
    style: 'currency',
    currency: 'RUB',
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
});

export function formatCurrency(amount: number): string {
    return rubleFormatter.format(amount);
}
