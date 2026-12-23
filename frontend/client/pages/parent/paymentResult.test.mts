import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import type { PaymentCheckResult } from '../../api/lockerMap.ts';
import { PENDING_RECHECK_MS, watchPaymentResult, type PaymentState } from './paymentResult.ts';

function harness(...answers: PaymentCheckResult[]) {
    const states: PaymentState[] = [];
    const scheduled: { callback: () => void; ms: number; cancelled: boolean }[] = [];
    let checks = 0;
    let bookings = 0;
    let signIns = 0;
    let answer!: (result: PaymentCheckResult) => void;
    const watch = watchPaymentResult({
        check: () => {
            checks += 1;
            const scripted = answers.shift();
            return scripted ? Promise.resolve(scripted) : new Promise(done => { answer = done; });
        },
        booked: () => { bookings += 1; },
        signIn: () => { signIns += 1; },
        onChange: state => states.push(state),
        later: (callback, ms) => {
            const entry = { callback, ms, cancelled: false };
            scheduled.push(entry);
            return () => { entry.cancelled = true; };
        },
    });
    return {
        ...watch, states, scheduled, answer: (result: PaymentCheckResult) => answer(result),
        checks: () => checks, bookings: () => bookings, signIns: () => signIns,
    };
}

describe('returning from the payment page', () => {
    test('goes on to the overview once the locker is booked', async () => {
        const { refresh, bookings, states } = harness({ kind: 'booked' });
        await refresh();
        assert.equal(bookings(), 1);
        assert.deepEqual(states, [{ view: 'checking', busy: true }]);
    });

    test('keeps checking a pending payment until it is booked', async () => {
        const { refresh, scheduled, bookings, states } = harness({ kind: 'pending' }, { kind: 'booked' });
        await refresh();
        assert.deepEqual(states.at(-1), { view: 'pending', busy: false });
        assert.equal(scheduled.length, 1);
        assert.equal(scheduled[0].ms, PENDING_RECHECK_MS);
        scheduled[0].callback();
        await Promise.resolve();
        await Promise.resolve();
        assert.equal(bookings(), 1);
    });

    test('offers the same checkout again after a declined payment', async () => {
        const { refresh, states, scheduled } = harness({ kind: 'failed', checkoutUrl: 'https://checkout.sumup.com/pay/a1' });
        await refresh();
        assert.deepEqual(states.at(-1), { view: 'failed', busy: false, checkoutUrl: 'https://checkout.sumup.com/pay/a1' });
        assert.equal(scheduled.length, 0);
    });

    test('shows an ended reservation, an unknown payment and an unreachable provider without checking again by itself', async () => {
        for (const kind of ['closed', 'not-found', 'provider-unavailable', 'error'] as const) {
            const { refresh, states, scheduled } = harness({ kind });
            await refresh();
            assert.deepEqual(states.at(-1), { view: kind, busy: false });
            assert.equal(scheduled.length, 0);
        }
    });

    test('checks again on request after the provider was unreachable', async () => {
        const { refresh, bookings, states } = harness({ kind: 'provider-unavailable' }, { kind: 'booked' });
        await refresh();
        await refresh();
        assert.deepEqual(states[2], { view: 'provider-unavailable', busy: true });
        assert.equal(bookings(), 1);
    });

    test('sends a signed-out guardian to the login', async () => {
        const { refresh, signIns, bookings } = harness({ kind: 'signed-out' });
        await refresh();
        assert.equal(signIns(), 1);
        assert.equal(bookings(), 0);
    });

    test('runs one check at a time and replaces a scheduled check with a requested one', async () => {
        const { refresh, scheduled, checks, answer } = harness({ kind: 'pending' });
        await refresh();
        const requested = refresh();
        const repeated = refresh();
        assert.equal(checks(), 2);
        assert.equal(scheduled[0].cancelled, true);
        answer({ kind: 'closed' });
        await Promise.all([requested, repeated]);
    });

    test('changes nothing after the guardian left the page', async () => {
        const { refresh, dispose, scheduled, states, bookings, answer } = harness({ kind: 'pending' });
        await refresh();
        const late = refresh();
        dispose();
        answer({ kind: 'booked' });
        await late;
        assert.equal(bookings(), 0);
        assert.deepEqual(states.at(-1), { view: 'pending', busy: true });
        assert.equal(scheduled.every(entry => entry.cancelled), true);
    });
});
