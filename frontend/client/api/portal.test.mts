import { describe, test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { addChild, changeChildClass, getClassOptions, getOverview } from './portal.ts';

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

describe('changing the class of a child', () => {
    beforeEach(signedInWithCsrfToken);

    test('puts the chosen class with the current CSRF token', async () => {
        recordAndRespondWith(200, { id: 'p1' });
        assert.deepEqual(await changeChildClass('p1', 'c2'), { kind: 'ok' });
        const [call] = calls;
        assert.equal(call.url, '/api/v1/pupils/p1/class');
        assert.equal(call.init.method, 'PUT');
        assert.equal((call.init.headers as Record<string, string>)['X-CSRFToken'], 'current-token');
        assert.deepEqual(JSON.parse(String(call.init.body)), { class_id: 'c2' });
    });

    test('an unknown class is sent as null', async () => {
        recordAndRespondWith(200, { id: 'p1' });
        assert.deepEqual(await changeChildClass('p1', null), { kind: 'ok' });
        assert.deepEqual(JSON.parse(String(calls[0].init.body)), { class_id: null });
    });

    test('a class the server no longer offers or a child that is gone is reported as invalid', async () => {
        recordAndRespondWith(422, { detail: 'Choose a class from a selectable school year.' });
        assert.deepEqual(await changeChildClass('p1', 'gone'), { kind: 'invalid' });
        recordAndRespondWith(404, { detail: 'Not Found' });
        assert.deepEqual(await changeChildClass('gone', 'c2'), { kind: 'invalid' });
    });

    test('server errors and network failures are reported as unavailable', async () => {
        recordAndRespondWith(503);
        assert.deepEqual(await changeChildClass('p1', null), { kind: 'unavailable' });
        globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
        assert.deepEqual(await changeChildClass('p1', null), { kind: 'unavailable' });
    });
});
