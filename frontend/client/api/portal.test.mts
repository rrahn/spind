import { describe, test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { addChild, getClassOptions, getOverview, revealAccessCode, updateChild } from './portal.ts';

function respondWith(status: number, body: unknown = {}) {
    globalThis.fetch = async () => new Response(JSON.stringify(body), { status });
}

test('a missing session means the guardian must sign in', async () => {
    respondWith(401);
    assert.deepEqual(await getOverview(), { kind: 'signed-out' });
});

test('a session the portal rejects is forbidden, so the page can offer sign-out instead of looping via sign-in', async () => {
    respondWith(403);
    assert.deepEqual(await getOverview(), { kind: 'forbidden' });
});

test('server errors and network failures are reported as unavailable, not as signed out', async () => {
    respondWith(502);
    assert.deepEqual(await getOverview(), { kind: 'unavailable' });
    globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
    assert.deepEqual(await getOverview(), { kind: 'unavailable' });
});

describe('class options for a new child', () => {
    test('lists the selectable school years with their classes', async () => {
        const years = [{ id: 'y1', label: '2026/27', classes: [{ id: 'c1', label: '7A' }] }];
        respondWith(200, years);
        assert.deepEqual(await getClassOptions(), { kind: 'ok', years });
    });

    test('server errors and network failures are reported as unavailable', async () => {
        respondWith(500);
        assert.deepEqual(await getClassOptions(), { kind: 'unavailable' });
        globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
        assert.deepEqual(await getClassOptions(), { kind: 'unavailable' });
    });
});

type Call = { url: string; init: RequestInit };
let calls: Call[];

function recordAndRespondWith(status: number, body: unknown = {}) {
    globalThis.fetch = async (input, init) => {
        calls.push({ url: String(input), init: init ?? {} });
        return new Response(JSON.stringify(body), { status });
    };
}

function signedInWithCsrfToken() {
    calls = [];
    Object.defineProperty(globalThis, 'document', { configurable: true, value: { cookie: 'sessionid=x; csrftoken=current-token' } });
}

describe('adding a child', () => {
    beforeEach(signedInWithCsrfToken);

    test('posts the child with an unknown class and the current CSRF token', async () => {
        recordAndRespondWith(200, { id: 'p1' });
        assert.deepEqual(await addChild({ first_name: 'Mila', last_name: 'Beispiel', class_id: null }), { kind: 'ok' });
        const [call] = calls;
        assert.equal(call.url, '/api/v1/pupils');
        assert.equal(call.init.method, 'POST');
        assert.equal((call.init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
        assert.deepEqual(JSON.parse(String(call.init.body)), { first_name: 'Mila', last_name: 'Beispiel', class_id: null });
    });

    test('a class the server no longer offers is reported as invalid', async () => {
        recordAndRespondWith(422, { detail: 'Choose a class from a selectable school year.' });
        assert.deepEqual(await addChild({ first_name: 'Mila', last_name: 'Beispiel', class_id: 'gone' }), { kind: 'invalid' });
        recordAndRespondWith(404, { detail: 'Not Found' });
        assert.deepEqual(await addChild({ first_name: 'Mila', last_name: 'Beispiel', class_id: 'gone' }), { kind: 'invalid' });
    });

    test('server errors and network failures are reported as unavailable', async () => {
        recordAndRespondWith(503);
        assert.deepEqual(await addChild({ first_name: 'Mila', last_name: 'Beispiel', class_id: null }), { kind: 'unavailable' });
        globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
        assert.deepEqual(await addChild({ first_name: 'Mila', last_name: 'Beispiel', class_id: null }), { kind: 'unavailable' });
    });
});

describe('updating the details of a child', () => {
    beforeEach(signedInWithCsrfToken);
    const details = { first_name: 'Mila', last_name: 'Neu', class_id: 'c2' };

    test('puts all details of the child with the current CSRF token', async () => {
        recordAndRespondWith(200, { id: 'p1' });
        assert.deepEqual(await updateChild('p1', details), { kind: 'ok' });
        const [call] = calls;
        assert.equal(call.url, '/api/v1/pupils/p1');
        assert.equal(call.init.method, 'PUT');
        assert.equal((call.init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
        assert.deepEqual(JSON.parse(String(call.init.body)), details);
    });

    test('rejected details or a child that is gone are reported as invalid', async () => {
        recordAndRespondWith(422, { detail: 'Choose a class from a selectable school year.' });
        assert.deepEqual(await updateChild('p1', details), { kind: 'invalid' });
        recordAndRespondWith(404, { detail: 'Not Found' });
        assert.deepEqual(await updateChild('gone', details), { kind: 'invalid' });
    });

    test('server errors and network failures are reported as unavailable', async () => {
        recordAndRespondWith(503);
        assert.deepEqual(await updateChild('p1', details), { kind: 'unavailable' });
        globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
        assert.deepEqual(await updateChild('p1', details), { kind: 'unavailable' });
    });
});

describe('revealing the code of a booking', () => {
    beforeEach(signedInWithCsrfToken);

    test('posts with the current CSRF token, bypasses caches and returns the code', async () => {
        recordAndRespondWith(200, { code: '0427' });
        assert.deepEqual(await revealAccessCode('b1'), { kind: 'ok', code: '0427' });
        const [call] = calls;
        assert.equal(call.url, '/api/v1/bookings/b1/access-code/reveal');
        assert.equal(call.init.method, 'POST');
        assert.equal(call.init.cache, 'no-store');
        assert.equal((call.init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
    });

    test('a code that is not ready yet is reported as not ready', async () => {
        recordAndRespondWith(409);
        assert.deepEqual(await revealAccessCode('b1'), { kind: 'not-ready' });
    });

    test('a missing session means the guardian must sign in', async () => {
        recordAndRespondWith(401);
        assert.deepEqual(await revealAccessCode('b1'), { kind: 'signed-out' });
    });

    test('an unreachable code system, server errors and network failures are reported as unavailable', async () => {
        recordAndRespondWith(503);
        assert.deepEqual(await revealAccessCode('b1'), { kind: 'unavailable' });
        globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
        assert.deepEqual(await revealAccessCode('b1'), { kind: 'unavailable' });
    });
});
