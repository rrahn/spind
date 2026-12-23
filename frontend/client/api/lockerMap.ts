// Locker picker data and reservations from the Django Ninja API. No websockets: availability is a snapshot,
// and the hold request is the one place where the database decides who gets a locker.

export type CompartmentStatus = 'free' | 'taken' | 'out_of_service' | 'held_by_pupil';
export type Compartment = { id: string; compartment: number; status: CompartmentStatus };
export type LockerUnit = { id: string; floor_id: string; number: number; x: number; y: number; compartments: Compartment[] };
export type MapFloor = { id: string; label: string; level: number; plan: string };
// The server picks the suggestion: the closest free compartment on the room's floor, else on the nearest floor.
export type RoomSuggestion = { unit_id: string; locker_id: string; crossed_floor: boolean };
export type MapRoom = {
    id: string; label: string; floor_id: string; x: number; y: number;
    suggestion: RoomSuggestion | null;
    nearby_unit_ids: string[];
};
// payment_pending: the guardian paid at SumUp; the hold now ends only with SumUp's answer, never by release or deadline.
export type ActiveHold = { id: string; locker_id: string; expires_at: string; payment_pending: boolean };
export type LockerMap = {
    school_year: { id: string; label: string; price_cents: number; currency: string };
    pupil: { id: string; first_name: string; class_label: string };
    classroom_id: string;
    floors: MapFloor[];
    rooms: MapRoom[];
    units: LockerUnit[];
    hold: ActiveHold | null;
};

// 'closed' (409): booking is closed, the class is not in the released year, or the pupil already has a locker.
export type LockerMapResult =
    | { kind: 'ok'; map: LockerMap }
    | { kind: 'signed-out' }
    | { kind: 'closed'; detail: string }
    | { kind: 'not-found' }
    | { kind: 'unavailable' };

async function detail(response: Response): Promise<string> {
    try {
        const body = await response.json();
        return typeof body?.detail === 'string' ? body.detail : '';
    } catch {
        return '';
    }
}

export async function getLockerMap(pupilId: string): Promise<LockerMapResult> {
    try {
        const response = await fetch(`/api/v1/pupils/${encodeURIComponent(pupilId)}/locker-map`, {
            credentials: 'same-origin', headers: { Accept: 'application/json' }, cache: 'no-store',
        });
        if (response.ok) return { kind: 'ok', map: await response.json() };
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 404) return { kind: 'not-found' };
        if (response.status === 409) return { kind: 'closed', detail: await detail(response) };
        return { kind: 'unavailable' };
    } catch {
        return { kind: 'unavailable' };
    }
}

const csrfToken = () => document.cookie.split('; ').find(row => row.startsWith('csrftoken='))?.split('=')[1] ?? '';

async function post(path: string, body: unknown): Promise<Response> {
    // A fresh browser, e.g. one returning from the payment page, has no CSRF cookie until allauth's config sets it.
    if (!csrfToken()) await fetch('/_allauth/browser/v1/config', { credentials: 'same-origin' });
    return fetch(path, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
        body: JSON.stringify(body),
    });
}

// 'rejected' (409/422): the server refused this locker. The caller reloads the map to tell
// "someone else was faster" apart from other reasons; the detail is shown for the latter.
export type ReserveResult =
    | { kind: 'ok'; hold: ActiveHold }
    | { kind: 'rejected'; detail: string }
    | { kind: 'signed-out' }
    | { kind: 'unavailable' };

export async function reserveLocker(pupilId: string, lockerId: string): Promise<ReserveResult> {
    try {
        const response = await post('/api/v1/holds', { pupil_id: pupilId, locker_id: lockerId });
        if (response.ok) {
            const hold = await response.json();
            return { kind: 'ok', hold: { id: hold.id, locker_id: hold.locker_id, expires_at: hold.expires_at, payment_pending: false } };
        }
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 409 || response.status === 422) return { kind: 'rejected', detail: await detail(response) };
        return { kind: 'unavailable' };
    } catch {
        return { kind: 'unavailable' };
    }
}

// 'payment-in-progress' (409): a checkout was started for this hold, so it keeps the locker until the payment resolves.
export type ReleaseResult = 'released' | 'payment-in-progress' | 'failed';

export async function releaseHold(holdId: string): Promise<ReleaseResult> {
    try {
        const response = await post(`/api/v1/holds/${encodeURIComponent(holdId)}/release`, {});
        if (response.ok) return 'released';
        return response.status === 409 ? 'payment-in-progress' : 'failed';
    } catch {
        return 'failed';
    }
}

// 'hold-gone' (409): the hold expired or is no longer active. 'provider-unavailable' (503) is retryable:
// the next call resumes the same payment attempt.
export type CheckoutResult =
    | { kind: 'ok'; checkoutUrl: string }
    | { kind: 'signed-out' }
    | { kind: 'hold-gone' }
    | { kind: 'provider-unavailable' }
    | { kind: 'failed' };

export async function startCheckout(holdId: string): Promise<CheckoutResult> {
    try {
        const response = await post(`/api/v1/holds/${encodeURIComponent(holdId)}/checkout`, {});
        if (response.ok) return { kind: 'ok', checkoutUrl: (await response.json()).checkout_url };
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 409) return { kind: 'hold-gone' };
        if (response.status === 503) return { kind: 'provider-unavailable' };
        return { kind: 'failed' };
    } catch {
        return { kind: 'failed' };
    }
}

// 'provider-unavailable' (503): the provider gave no answer; nothing changed and a later check may succeed.
export type PaymentCheckResult =
    | { kind: 'booked' }
    | { kind: 'pending' }
    | { kind: 'failed'; checkoutUrl: string }
    | { kind: 'closed' }
    | { kind: 'signed-out' }
    | { kind: 'not-found' }
    | { kind: 'provider-unavailable' }
    | { kind: 'error' };

export async function checkPayment(attemptId: string): Promise<PaymentCheckResult> {
    try {
        const response = await post(`/api/v1/payment-attempts/${encodeURIComponent(attemptId)}/check`, {});
        if (response.ok) {
            const body: { status: 'booked' | 'pending' | 'failed' | 'closed'; checkout_url: string } = await response.json();
            return body.status === 'failed' ? { kind: 'failed', checkoutUrl: body.checkout_url } : { kind: body.status };
        }
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 404) return { kind: 'not-found' };
        if (response.status === 503) return { kind: 'provider-unavailable' };
        return { kind: 'error' };
    } catch {
        return { kind: 'error' };
    }
}
