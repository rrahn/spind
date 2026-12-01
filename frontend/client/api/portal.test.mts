import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getOverview } from './portal.ts';

function respondWith(status: number, body: unknown = {}) {
    globalThis.fetch = async () => new Response(JSON.stringify(body), { status });
}

test('a missing session or an unverified email both mean the guardian must sign in', async () => {
    for (const status of [401, 403]) {
        respondWith(status);
        assert.deepEqual(await getOverview(), { kind: 'signed-out' });
    }
});

test('server errors and network failures are reported as unavailable, not as signed out', async () => {
    respondWith(502);
    assert.deepEqual(await getOverview(), { kind: 'unavailable' });
    globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
    assert.deepEqual(await getOverview(), { kind: 'unavailable' });
});
