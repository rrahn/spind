// Guardian portal data from the Django Ninja API, reached same-origin via the Caddy edge.

export type Child = { id: string; first_name: string; last_name: string; class_id: string | null; class_label: string | null; classroom: string | null; can_book: boolean };
export type BookingStatus = 'confirmed' | 'cancelled' | 'revoked' | 'ended';
export type CodeStatus = 'pending' | 'ready' | 'error';
export type OverviewBooking = {
    id: string; pupil_id: string; child_name: string; locker: string; location: string;
    class_label: string; school_year: string; status: BookingStatus; booked_at: string;
    code_status: CodeStatus | null;
};
export type Overview = {
    guardian: { first_name: string; last_name: string; email: string };
    children: Child[];
    current_bookings: OverviewBooking[];
    past_bookings: OverviewBooking[];
    release: { open: boolean; school_year: string | null };
};

// 'forbidden' (403): signed in, but not as a verified guardian (e.g. a staff session); sending it to sign-in would loop back here.
export type OverviewResult = { kind: 'ok'; overview: Overview } | { kind: 'signed-out' } | { kind: 'forbidden' } | { kind: 'unavailable' };

export async function getOverview(): Promise<OverviewResult> {
    try {
        const response = await fetch('/api/v1/overview', { credentials: 'same-origin', headers: { Accept: 'application/json' } });
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 403) return { kind: 'forbidden' };
        if (!response.ok) return { kind: 'unavailable' };
        return { kind: 'ok', overview: await response.json() };
    } catch {
        return { kind: 'unavailable' };
    }
}

export type ClassOption = { id: string; label: string };
export type ClassYearOption = { id: string; label: string; classes: ClassOption[] };
export type ClassOptionsResult = { kind: 'ok'; years: ClassYearOption[] } | { kind: 'unavailable' };

export async function getClassOptions(): Promise<ClassOptionsResult> {
    try {
        const response = await fetch('/api/v1/pupil-class-options', { credentials: 'same-origin', headers: { Accept: 'application/json' } });
        if (!response.ok) return { kind: 'unavailable' };
        return { kind: 'ok', years: await response.json() };
    } catch {
        return { kind: 'unavailable' };
    }
}

export type NewChild = { first_name: string; last_name: string; class_id: string | null };
// 'invalid' (404/422): the chosen class is unknown or no longer selectable.
export type AddChildResult = { kind: 'ok' } | { kind: 'invalid' } | { kind: 'unavailable' };

// Read per request because login rotates the token.
const csrfToken = () => document.cookie.split('; ').find(row => row.startsWith('csrftoken='))?.split('=')[1] ?? '';

async function send(method: 'POST' | 'PUT', path: string, body: unknown): Promise<AddChildResult> {
    try {
        const response = await fetch(path, {
            method,
            credentials: 'same-origin',
            headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
            body: JSON.stringify(body),
        });
        if (response.ok) return { kind: 'ok' };
        if (response.status === 404 || response.status === 422) return { kind: 'invalid' };
        return { kind: 'unavailable' };
    } catch {
        return { kind: 'unavailable' };
    }
}

export function addChild(child: NewChild): Promise<AddChildResult> {
    return send('POST', '/api/v1/pupils', child);
}

// 'invalid' (404/422): the child is gone, a name is rejected, or the class is unknown or no longer selectable;
// a 404 cannot tell a missing child from an unknown class.
export type UpdateChildResult = AddChildResult;

export function updateChild(childId: string, details: NewChild): Promise<UpdateChildResult> {
    return send('PUT', `/api/v1/pupils/${encodeURIComponent(childId)}`, details);
}

export type RevealAccessCodeResult =
    | { kind: 'ok'; code: string }
    | { kind: 'not-ready' }
    | { kind: 'signed-out' }
    | { kind: 'unavailable' };

// Asks for the code only when the guardian wants to see it; nothing may cache the answer.
export async function revealAccessCode(bookingId: string): Promise<RevealAccessCodeResult> {
    try {
        const response = await fetch(`/api/v1/bookings/${encodeURIComponent(bookingId)}/access-code/reveal`, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { Accept: 'application/json', 'X-CSRFToken': csrfToken() },
        });
        if (response.status === 401) return { kind: 'signed-out' };
        if (response.status === 409) return { kind: 'not-ready' };
        if (!response.ok) return { kind: 'unavailable' };
        const { code } = await response.json();
        return { kind: 'ok', code };
    } catch {
        return { kind: 'unavailable' };
    }
}
