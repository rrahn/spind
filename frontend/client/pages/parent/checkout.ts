import type { CheckoutResult } from '../../api/lockerMap';

// The fake payment provider sends guardians here instead of to SumUp's hosted checkout.
export const TEST_PAYMENT_PATH = '/konto/testzahlung/:attemptId';

export const PAYMENT_IN_PROGRESS = 'Die Bezahlung für diese Reservierung läuft bereits. Die Reservierung kann deshalb gerade nicht aufgehoben werden.';

export type CheckoutError = 'hold-gone' | 'provider-unavailable' | 'failed';
export type CheckoutState = { pending: boolean; error?: CheckoutError };

export const CHECKOUT_ERRORS: Record<CheckoutError, string> = {
    'hold-gone': 'Deine Reservierung ist abgelaufen oder nicht mehr aktiv. Bitte wähle das Fach erneut aus.',
    'provider-unavailable': 'Der Zahlungsdienst ist gerade nicht erreichbar. Bitte versuche es gleich noch einmal.',
    failed: 'Die Bezahlung konnte nicht gestartet werden. Bitte versuche es erneut.',
};

type CheckoutDeps = {
    start: (holdId: string) => Promise<CheckoutResult>;
    // Full navigation: the real provider's checkout page is external.
    open: (checkoutUrl: string) => void;
    signIn: () => void;
    onChange: (state: CheckoutState) => void;
};

export type CheckoutAction = { pay: (holdId: string) => Promise<void>; dispose: () => void };

// Starts at most one checkout at a time; after a successful start it stays pending while the browser leaves the page.
// After dispose (the guardian left the summary), a late response neither navigates nor updates the page.
export function checkoutAction({ start, open, signIn, onChange }: CheckoutDeps): CheckoutAction {
    let pending = false;
    let disposed = false;
    const pay = async (holdId: string) => {
        if (pending || disposed) return;
        pending = true;
        onChange({ pending: true });
        const result = await start(holdId);
        if (disposed) return;
        if (result.kind === 'ok') {
            open(result.checkoutUrl);
            return;
        }
        pending = false;
        if (result.kind === 'signed-out') {
            onChange({ pending: false });
            signIn();
            return;
        }
        onChange({ pending: false, error: result.kind });
    };
    return { pay, dispose: () => { disposed = true; } };
}
