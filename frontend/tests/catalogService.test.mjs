import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';

import { CatalogService } from '../dist/services/catalogService.js';

const originalFetch = globalThis.fetch;
const originalStorage = globalThis.localStorage;

afterEach(() => {
    globalThis.fetch = originalFetch;
    globalThis.localStorage = originalStorage;
});

function authenticate() {
    const token = ['header', Buffer.from(JSON.stringify({ sub: 'user@example.com' })).toString('base64url'), 'signature'].join('.');
    globalThis.localStorage = { getItem: () => token };
}

for (const mode of ['personalized', 'general']) {
    test(`catalog exposes ${mode} recommendation mode`, async () => {
        authenticate();
        let requestedUrl;
        let cacheMode;
        globalThis.fetch = async (url, options) => {
            requestedUrl = url;
            cacheMode = options.cache;
            return new Response(JSON.stringify([{ id: 7, name: 'Item' }]), {
                headers: { 'X-Recommendation-Mode': mode },
            });
        };
        const result = await CatalogService.getProducts();
        assert.equal(result.mode, mode);
        assert.equal(result.products[0].id, 7);
        assert.equal(requestedUrl, '/api/products/user%40example.com');
        assert.equal(cacheMode, 'no-store');
    });
}

test('opening product details sends an authenticated view request', async () => {
    authenticate();
    let method;
    let url;
    globalThis.fetch = async (requestUrl, options) => {
        url = requestUrl;
        method = options.method;
        return new Response(null, { status: 204 });
    };
    await CatalogService.recordProductView(7);
    assert.equal(url, '/api/products/7/view');
    assert.equal(method, 'POST');
});
