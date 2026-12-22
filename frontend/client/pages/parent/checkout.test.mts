import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { matchPath } from 'react-router-dom';
import type { CheckoutResult } from '../../api/lockerMap.ts';
import { CHECKOUT_ERRORS, checkoutAction, type CheckoutState, TEST_PAYMENT_PATH } from './checkout.ts';

function deferred() {
    let resolve!: (result: CheckoutResult) => void;
    const promise = new Promise<CheckoutResult>(done => { resolve = done; });
    return { promise, resolve };
}

function harness() {
    const started: string[] = [];
    const opened: string[] = [];
    const states: CheckoutState[] = [];
    let signIns = 0;
    const response = deferred();
    const { pay, dispose } = checkoutAction({
        start: holdId => { started.push(holdId); return response.promise; },
        open: url => opened.push(url),
        signIn: () => { signIns += 1; },
        onChange: state => states.push(state),
    });
    return { pay, dispose, started, opened, states, respond: response.resolve, signIns: () => signIns };
}

describe('paying from the booking summary', () => {
    test('starts the checkout once and navigates to its URL', async () => {
        const { pay, started, opened, respond } = harness();
        const click = pay('h1');
        const doubleClick = pay('h1');
        respond({ kind: 'ok', checkoutUrl: '/konto/testzahlung/a1' });
        await Promise.all([click, doubleClick]);
        assert.deepEqual(started, ['h1']);
        assert.deepEqual(opened, ['/konto/testzahlung/a1']);
    });

    test('keeps the button disabled while the checkout starts and the browser leaves', async () => {
        const { pay, states, respond } = harness();
        const click = pay('h1');
        assert.deepEqual(states, [{ pending: true }]);
        respond({ kind: 'ok', checkoutUrl: '/konto/testzahlung/a1' });
        await click;
        assert.deepEqual(states, [{ pending: true }]);
    });

    test('shows why a gone hold or an unreachable provider stopped the payment and allows a retry', async () => {
        for (const kind of ['hold-gone', 'provider-unavailable', 'failed'] as const) {
            const { pay, started, states, opened, respond } = harness();
            const click = pay('h1');
            respond({ kind });
            await click;
            assert.deepEqual(states.at(-1), { pending: false, error: kind });
            assert.deepEqual(opened, []);
            await pay('h1');
            assert.equal(started.length, 2);
        }
        assert.match(CHECKOUT_ERRORS['hold-gone'], /abgelaufen oder nicht mehr aktiv/);
        assert.equal(CHECKOUT_ERRORS['provider-unavailable'], 'Der Zahlungsdienst ist gerade nicht erreichbar. Bitte versuche es gleich noch einmal.');
    });

    test('sends a signed-out guardian to the login without an error', async () => {
        const { pay, states, signIns, respond } = harness();
        const click = pay('h1');
        respond({ kind: 'signed-out' });
        await click;
        assert.deepEqual(states.at(-1), { pending: false });
        assert.equal(signIns(), 1);
    });

    test('ignores a late response after the guardian left the summary', async () => {
        for (const result of [{ kind: 'ok', checkoutUrl: '/konto/testzahlung/a1' }, { kind: 'signed-out' }, { kind: 'failed' }] as const) {
            const { pay, dispose, opened, states, signIns, respond } = harness();
            const click = pay('h1');
            dispose();
            respond(result);
            await click;
            assert.deepEqual(opened, []);
            assert.equal(signIns(), 0);
            assert.deepEqual(states, [{ pending: true }]);
        }
    });
});

describe('the test payment page', () => {
    test('is routed from the fake provider checkout URL with its attempt id', () => {
        const url = new URL('http://app.example.invalid/konto/testzahlung/3f2a9c1e-5b7d-4e8a-9c0f-1a2b3c4d5e6f');
        assert.equal(matchPath(TEST_PAYMENT_PATH, url.pathname)?.params.attemptId, '3f2a9c1e-5b7d-4e8a-9c0f-1a2b3c4d5e6f');
    });
});
