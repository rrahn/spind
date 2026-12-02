import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getOverview } from './portal.ts';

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
