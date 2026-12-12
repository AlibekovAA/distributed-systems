import { CatalogService } from '../../services/catalogService.js';
import type { Product } from '../../services/catalogService.js';
import NotificationManager from '../../utils/notifications.js';
import { authGuard } from '../../utils/authGuard.js';
import LoaderManager from '../../utils/loader.js';
import { initializeLogout } from '../../utils/logout.js';
import { createStatePanel } from '../../utils/statePanel.js';
import { formatCurrency } from '../../utils/currency.js';

function createProductCard({ id, name, description, price, quantity }: Product): HTMLElement {
    const productCard = document.createElement('article');
    productCard.className = 'product-card';

    const productInfo = document.createElement('div');
    productInfo.className = 'product-info';

    const productName = document.createElement('div');
    productName.className = 'product-name';
    productName.textContent = name;

    const productDescription = document.createElement('div');
    productDescription.className = 'product-description';
    productDescription.textContent = description;

    const details = document.createElement('details');
    details.className = 'product-description-details';
    const summary = document.createElement('summary');
    summary.textContent = 'View details';
    details.append(summary, productDescription);
    details.addEventListener('toggle', () => {
        if (details.open) {
            void CatalogService.recordProductView(id).catch(() =>
                NotificationManager.error('Could not record product view'),
            );
        }
    });

    const productDetails = document.createElement('div');
    productDetails.className = 'product-details';

    const productPrice = document.createElement('div');
    productPrice.className = 'product-price';
    productPrice.textContent = formatCurrency(price);

    const productQuantity = document.createElement('div');
    productQuantity.className = 'product-quantity';
    productQuantity.textContent = `In stock: ${quantity} pcs.`;

    productDetails.appendChild(productPrice);
    productDetails.appendChild(productQuantity);
    productInfo.appendChild(productName);
    productInfo.appendChild(details);
    productInfo.appendChild(productDetails);

    const addToCartButton = document.createElement('button');
    addToCartButton.className = 'add-to-cart-btn';
    addToCartButton.dataset.productId = String(id);
    addToCartButton.setAttribute('aria-label', `Add ${name} to cart`);

    const cartIcon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    cartIcon.setAttribute('class', 'cart-icon');
    cartIcon.setAttribute('viewBox', '0 0 24 24');
    cartIcon.setAttribute('fill', 'none');
    cartIcon.setAttribute('stroke', 'currentColor');
    cartIcon.setAttribute('stroke-width', '2');
    cartIcon.setAttribute('aria-hidden', 'true');
    const cartPath = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    cartPath.setAttribute('d', 'M3 4h2l2.5 11h10l2-7H6M9 19h.01M17 19h.01');
    cartIcon.appendChild(cartPath);

    addToCartButton.appendChild(cartIcon);
    addToCartButton.appendChild(document.createTextNode('Add to Cart'));

    productCard.appendChild(productInfo);
    productCard.appendChild(addToCartButton);

    return productCard;
}

async function handleAddToCartClick(event: Event): Promise<void> {
    const target = event.target as HTMLElement | null;
    if (!target) return;

    const button = target.closest('.add-to-cart-btn');
    if (!(button instanceof HTMLButtonElement)) return;

    const productId = button.dataset.productId;
    if (!productId) return;

    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    try {
        await LoaderManager.wrap(CatalogService.addToCart(Number(productId)));
        NotificationManager.success('Product added to cart');
    } catch {
        NotificationManager.error('Failed to add product to cart');
    } finally {
        button.disabled = false;
        button.removeAttribute('aria-busy');
    }
}

async function initializeCatalog() {
    if (!(await authGuard())) return;

    const catalogContent = document.querySelector('.catalog-content');
    if (!catalogContent) return;
    const catalogContainer = document.querySelector('.catalog-container');
    catalogContainer?.setAttribute('aria-busy', 'true');

    try {
        const { products, mode } = await LoaderManager.wrap(CatalogService.getProducts(), true);
        catalogContent.querySelector('.products-grid, .state-panel, .general-catalog-notice')?.remove();

        if (mode === 'general') {
            const notice = document.createElement('p');
            notice.className = 'general-catalog-notice';
            notice.setAttribute('role', 'status');
            notice.textContent = 'Personal recommendations are temporarily unavailable. Showing the general catalog.';
            catalogContent.appendChild(notice);
        }

        if (!products.length) {
            catalogContent.appendChild(
                createStatePanel({
                    type: 'empty',
                    title: 'Catalog is empty',
                    description: 'Products will appear here when they become available.',
                }),
            );
            return;
        }

        const productsGrid = document.createElement('div');
        productsGrid.className = 'products-grid';

        products.forEach((product) => {
            const productCard = createProductCard(product);
            productsGrid.appendChild(productCard);
        });

        catalogContent.appendChild(productsGrid);

        productsGrid.addEventListener('click', handleAddToCartClick);
    } catch {
        NotificationManager.error('Failed to load product catalog');
        catalogContent.querySelector('.products-grid, .state-panel, .general-catalog-notice')?.remove();
        catalogContent.appendChild(
            createStatePanel({
                type: 'error',
                title: "Couldn't load product catalog",
                description: 'Check your connection and try again.',
                action: {
                    kind: 'button',
                    label: 'Try Again',
                    className: 'btn retry-btn',
                    onClick: initializeCatalog,
                },
            }),
        );
    } finally {
        catalogContainer?.setAttribute('aria-busy', 'false');
    }
}

document.addEventListener('DOMContentLoaded', () => {
    initializeLogout();
    initializeCatalog();
});

window.addEventListener('pageshow', (event) => {
    if (event.persisted) void initializeCatalog();
});
