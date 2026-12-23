import type { PaymentCheckResult } from '../../api/lockerMap';

export const PENDING_RECHECK_MS = 3000;
export const BOOKED_NOTICE = 'Bezahlung erfolgreich – das Fach ist gebucht.';

export type PaymentView = 'checking' | 'pending' | 'failed' | 'closed' | 'provider-unavailable' | 'not-found' | 'error';
export type PaymentState = { view: PaymentView; busy: boolean; checkoutUrl?: string };

type PaymentResultDeps = {
    check: () => Promise<PaymentCheckResult>;
    booked: () => void;
    signIn: () => void;
    onChange: (state: PaymentState) => void;
    // Runs the callback once after the delay and returns a function that cancels it.
    later: (callback: () => void, ms: number) => () => void;
};

export type PaymentResultWatch = { refresh: () => Promise<void>; dispose: () => void };

// Checks the payment the guardian returned from and keeps checking while it is pending.
// One check runs at a time; after dispose (the guardian left the page) late answers change nothing.
export function watchPaymentResult({ check, booked, signIn, onChange, later }: PaymentResultDeps): PaymentResultWatch {
    let state: PaymentState = { view: 'checking', busy: false };
    let busy = false;
    let disposed = false;
    let cancelRecheck = () => {};

    const show = (next: PaymentState) => {
        state = next;
        onChange(next);
    };

    const refresh = async () => {
        if (busy || disposed) return;
        busy = true;
        cancelRecheck();
        show({ ...state, busy: true });
        const result = await check();
        busy = false;
        if (disposed) return;
        switch (result.kind) {
        case 'booked':
            booked();
            return;
        case 'signed-out':
            signIn();
            return;
        case 'failed':
            show({ view: 'failed', busy: false, checkoutUrl: result.checkoutUrl });
            return;
        case 'pending':
            show({ view: 'pending', busy: false });
            cancelRecheck = later(refresh, PENDING_RECHECK_MS);
            return;
        default:
            show({ view: result.kind, busy: false });
        }
    };

    return {
        refresh,
        dispose: () => {
            disposed = true;
            cancelRecheck();
        },
    };
}
