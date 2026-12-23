import type { Meta, StoryObj } from '@storybook/react';
import { http, HttpResponse } from 'msw';
import { reactRouterParameters } from 'storybook-addon-remix-react-router';
import { demoLockerMap, withHold, withTaken } from '../../api/lockerMap.fixture';
import type { LockerMap } from '../../api/lockerMap';
import LockerPickerPage from './LockerPickerPage';

const MAP_URL = '/api/v1/pupils/:pupilId/locker-map';
const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60000).toISOString();

/** Serves a map that the reserve and release handlers can change, like the real API would. */
function liveApi(initial: () => LockerMap, reserve: 'wins' | 'loses') {
    let map = initial();
    return [
        http.get(MAP_URL, () => HttpResponse.json(map)),
        http.post('/api/v1/holds', async ({ request }) => {
            const { locker_id: lockerId } = await request.json() as { locker_id: string };
            if (reserve === 'loses') {
                map = withTaken(map, lockerId);
                return HttpResponse.json({ detail: 'This locker was selected by someone else. Choose another locker.' }, { status: 409 });
            }
            const expires = inMinutes(30);
            map = withHold(map, lockerId, expires);
            return HttpResponse.json({ id: 'h1', locker_id: lockerId, expires_at: expires, status: 'active' });
        }),
        http.post('/api/v1/holds/:holdId/release', () => {
            map = initial();
            return HttpResponse.json({ id: 'h1', status: 'released' });
        }),
    ];
}

const meta = {
    title: 'Eltern/Schließfach wählen',
    component: LockerPickerPage,
    parameters: {
        layout: 'fullscreen',
        reactRouter: reactRouterParameters({
            location: { pathParams: { pupilId: 'p1' } },
            routing: { path: '/konto/schliessfach/:pupilId' },
        }),
    },
} satisfies Meta<typeof LockerPickerPage>;

export default meta;
type Story = StoryObj<typeof meta>;

/** Opens on the classroom floor; reserving succeeds and offers payment. */
export const Default: Story = { parameters: { msw: { handlers: liveApi(demoLockerMap, 'wins') } } };

/** Pick any free compartment and press reserve: another family was faster. */
export const SomeoneElseWasFaster: Story = { parameters: { msw: { handlers: liveApi(demoLockerMap, 'loses') } } };

/** The guardian comes back to a reservation that is still running. */
export const ExistingReservation: Story = {
    parameters: { msw: { handlers: liveApi(() => withHold(demoLockerMap(), 'l101-10', inMinutes(12)), 'wins') } },
};

/** The guardian paid at SumUp and came back before SumUp answered. */
export const PaymentPending: Story = {
    parameters: { msw: { handlers: liveApi(() => withHold(demoLockerMap(), 'l101-10', inMinutes(-3), true), 'wins') } },
};

/** A floor whose plan has not been drawn yet still lists its lockers. */
export const MissingPlan: Story = {
    parameters: {
        msw: {
            handlers: liveApi(() => {
                const map = demoLockerMap();
                return { ...map, floors: map.floors.map(f => (f.level === 1 ? { ...f, plan: '/assets/plans/missing.svg' } : f)) };
            }, 'wins'),
        },
    },
};

export const BookingClosed: Story = {
    parameters: { msw: { handlers: [http.get(MAP_URL, () => HttpResponse.json({ detail: 'Booking is closed.' }, { status: 409 }))] } },
};
