import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { allauth } from './allauth.ts';

type Call = { url: string; init: RequestInit };
let calls: Call[];

beforeEach(() => {
    calls = [];
    Object.defineProperty(globalThis, 'document', {
        configurable: true,
        value: { cookie: 'csrftoken=before-login' },
    });
});

function respondWith(status: number, body: unknown) {
    globalThis.fetch = async (input, init) => {
        calls.push({ url: String(input), init: init ?? {} });
        return new Response(JSON.stringify(body), { status });
    };
}

test('sends the CSRF token that is current at request time, since login rotates it', async () => {
    respondWith(200, { status: 200 });
    await allauth.login('parent@example.invalid', 'secret');
    document.cookie = 'sessionid=x; csrftoken=after-login';
    await allauth.logout();
    assert.deepEqual(calls.map(c => [c.init.method, (c.init.headers as Record<string, string>)['X-CSRFToken']]), [
        ['POST', 'before-login'],
        ['DELETE', 'after-login'],
    ]);
});

test('turns a network failure into an error response instead of throwing', async () => {
    globalThis.fetch = (async () => { throw new TypeError('Failed to fetch'); }) as typeof fetch;
    const response = await allauth.login('parent@example.invalid', 'secret');
    assert.equal(response.status, 0);
    assert.equal(response.errors?.[0].code, 'unavailable');
});
