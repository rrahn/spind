// Guardian portal data from the Django Ninja API, reached same-origin via the Express proxy (/api/v1 → /api).

export type Child = { id: string; first_name: string; last_name: string; class_label: string | null; classroom: string | null; can_book: boolean };
export type BookingStatus = 'confirmed' | 'cancelled' | 'ended';
export type OverviewBooking = {
    id: string; pupil_id: string; child_name: string; locker: string; location: string;
    classroom: string; school_year: string; status: BookingStatus; booked_at: string;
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
