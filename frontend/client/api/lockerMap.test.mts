import { describe, test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { checkPayment, getLockerMap, releaseHold, reserveLocker, startCheckout } from './lockerMap.ts';
import { demoLockerMap } from './lockerMap.fixture.ts';

type Call = { url: string; init: RequestInit };
let calls: Call[];

function respondWith(status: number, body: unknown = {}) {
    globalThis.fetch = async (input, init) => {
        calls.push({ url: String(input), init: init ?? {} });
        return new Response(JSON.stringify(body), { status });
    };
}

function failNetwork() {
    globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
}

function signedInWithCsrfToken() {
    calls = [];
    Object.defineProperty(globalThis, 'document', { configurable: true, value: { cookie: 'sessionid=x; csrftoken=current-token' } });
}

describe('loading the locker map', () => {
    beforeEach(signedInWithCsrfToken);

    test('always asks the server for a fresh snapshot of the pupil map', async () => {
        const map = demoLockerMap();
        respondWith(200, map);
        assert.deepEqual(await getLockerMap('p 1'), { kind: 'ok', map });
        assert.equal(calls[0].url, '/api/v1/pupils/p%201/locker-map');
        assert.equal(calls[0].init.cache, 'no-store');
    });

    test('tells a missing session, an unknown pupil and closed booking apart', async () => {
        respondWith(401);
        assert.deepEqual(await getLockerMap('p1'), { kind: 'signed-out' });
        respondWith(404);
        assert.deepEqual(await getLockerMap('p1'), { kind: 'not-found' });
        respondWith(409, { detail: 'Booking is closed.' });
        assert.deepEqual(await getLockerMap('p1'), { kind: 'closed', detail: 'Booking is closed.' });
    });

    test('server errors and network failures are reported as unavailable', async () => {
        respondWith(500);
        assert.deepEqual(await getLockerMap('p1'), { kind: 'unavailable' });
        failNetwork();
        assert.deepEqual(await getLockerMap('p1'), { kind: 'unavailable' });
    });
});

describe('reserving a locker', () => {
    beforeEach(signedInWithCsrfToken);

    test('posts the pupil and locker with the current CSRF token and returns the hold', async () => {
        respondWith(200, { id: 'h1', locker_id: 'l2-7', expires_at: '2027-09-01T08:30:00Z', status: 'active' });
        assert.deepEqual(await reserveLocker('p1', 'l2-7'),
            { kind: 'ok', hold: { id: 'h1', locker_id: 'l2-7', expires_at: '2027-09-01T08:30:00Z', payment_pending: false } });
        const [call] = calls;
        assert.equal(call.url, '/api/v1/holds');
        assert.equal(call.init.method, 'POST');
        assert.equal((call.init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
        assert.deepEqual(JSON.parse(String(call.init.body)), { pupil_id: 'p1', locker_id: 'l2-7' });
    });

    test('a locker someone else reserved first, or one the server refuses, is rejected with its reason', async () => {
        respondWith(409, { detail: 'This locker was selected by someone else. Choose another locker.' });
        assert.deepEqual(await reserveLocker('p1', 'l2-7'),
            { kind: 'rejected', detail: 'This locker was selected by someone else. Choose another locker.' });
        respondWith(422, { detail: 'Pupil class is not valid for this school year.' });
        assert.deepEqual(await reserveLocker('p1', 'l2-7'),
            { kind: 'rejected', detail: 'Pupil class is not valid for this school year.' });
    });

    test('a missing session and failures are not mistaken for a lost locker', async () => {
        respondWith(401);
        assert.deepEqual(await reserveLocker('p1', 'l2-7'), { kind: 'signed-out' });
        respondWith(503);
        assert.deepEqual(await reserveLocker('p1', 'l2-7'), { kind: 'unavailable' });
        failNetwork();
        assert.deepEqual(await reserveLocker('p1', 'l2-7'), { kind: 'unavailable' });
    });
});

describe('releasing a reservation', () => {
    beforeEach(signedInWithCsrfToken);

    test('posts the release with the current CSRF token', async () => {
        respondWith(200, { id: 'h1', status: 'released' });
        assert.equal(await releaseHold('h1'), 'released');
        assert.equal(calls[0].url, '/api/v1/holds/h1/release');
        assert.equal((calls[0].init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
    });

    test('a hold with a payment in progress is told apart from a failed release', async () => {
        respondWith(409, { detail: 'Payment in progress. The hold cannot be released yet.' });
        assert.equal(await releaseHold('h1'), 'payment-in-progress');
        respondWith(500);
        assert.equal(await releaseHold('h1'), 'failed');
        failNetwork();
        assert.equal(await releaseHold('h1'), 'failed');
    });
});

describe('starting a checkout', () => {
    beforeEach(signedInWithCsrfToken);

    test('posts an empty body with the current CSRF token and returns the checkout URL', async () => {
        respondWith(200, { id: 'a1', status: 'pending', checkout_url: 'https://checkout.sumup.com/pay/a1', expires_at: '2027-09-01T08:30:00Z' });
        assert.deepEqual(await startCheckout('h 1'), { kind: 'ok', checkoutUrl: 'https://checkout.sumup.com/pay/a1' });
        assert.equal(calls[0].url, '/api/v1/holds/h%201/checkout');
        assert.equal(calls[0].init.method, 'POST');
        assert.equal((calls[0].init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
        assert.deepEqual(JSON.parse(String(calls[0].init.body)), {});
    });

    test('tells a missing session, a gone hold and an unreachable provider apart', async () => {
        respondWith(401);
        assert.deepEqual(await startCheckout('h1'), { kind: 'signed-out' });
        respondWith(409, { detail: 'This hold is no longer active. Choose a locker again.' });
        assert.deepEqual(await startCheckout('h1'), { kind: 'hold-gone' });
        respondWith(503);
        assert.deepEqual(await startCheckout('h1'), { kind: 'provider-unavailable' });
    });

    test('other refusals and network failures are reported as failed', async () => {
        respondWith(403);
        assert.deepEqual(await startCheckout('h1'), { kind: 'failed' });
        respondWith(404);
        assert.deepEqual(await startCheckout('h1'), { kind: 'failed' });
        failNetwork();
        assert.deepEqual(await startCheckout('h1'), { kind: 'failed' });
    });
});

describe('checking a payment', () => {
    beforeEach(signedInWithCsrfToken);

    test('gets a CSRF cookie first when the browser returns from the payment page without one', async () => {
        const cookies = { cookie: 'sessionid=x' };
        Object.defineProperty(globalThis, 'document', { configurable: true, value: cookies });
        globalThis.fetch = async (input, init) => {
            calls.push({ url: String(input), init: init ?? {} });
            if (String(input).endsWith('/config')) cookies.cookie = 'sessionid=x; csrftoken=fresh-token';
            return new Response(JSON.stringify({ id: 'a1', status: 'pending', checkout_url: 'u', booking_id: null }), { status: 200 });
        };
        assert.deepEqual(await checkPayment('a1'), { kind: 'pending' });
        assert.deepEqual(calls.map(call => call.url), ['/_allauth/browser/v1/config', '/api/v1/payment-attempts/a1/check']);
        assert.equal((calls[1].init.headers as Record<string, string>)['X-CSRFToken'], 'fresh-token');
    });

    test('keeps the checkout of a declined payment and tells a missing session, an unknown attempt and an unreachable provider apart', async () => {
        respondWith(200, { id: 'a1', status: 'failed', checkout_url: 'https://checkout.sumup.com/pay/a1', booking_id: null });
        assert.deepEqual(await checkPayment('a1'), { kind: 'failed', checkoutUrl: 'https://checkout.sumup.com/pay/a1' });
        assert.equal(calls.length, 1);
        respondWith(401);
        assert.deepEqual(await checkPayment('a1'), { kind: 'signed-out' });
        respondWith(404);
        assert.deepEqual(await checkPayment('a1'), { kind: 'not-found' });
        respondWith(503);
        assert.deepEqual(await checkPayment('a1'), { kind: 'provider-unavailable' });
    });
});
