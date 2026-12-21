import type { CompartmentStatus, LockerMap, LockerUnit, MapRoom } from './lockerMap';

const doors = (unit: number, size: number, states: Partial<Record<number, CompartmentStatus>> = {}) =>
    Array.from({ length: size }, (_, index) => ({
        id: `l${unit}-${index + 1}`, compartment: index + 1, status: states[index + 1] ?? 'free',
    }));

// Every floor starts from the EG placement; per-floor adjustments replace these anchors later.
const roomAnchors = [[470, 2650], [1415, 2650], [1600, 10300], [2735, 8300], [4435, 8300], [5565, 8300], [7830, 8300]];
const roomLabels = [
    ['007', '012', '003', '041', '045', '048', '052'],
    ['103', '114', '101', '141', '145', '148', '152'],
    ['201', '209', '203', '241', '245', '248', '252'],
    ['301', '309', '303', '341', '345', '348', '352'],
];

// Shared cabinet spots: eight along the top corridor, then the pair at the stairs (bottom left).
const unitAnchors = [
    [2130, 3760], [2770, 3760], [3260, 3760], [3890, 3760],
    [4970, 3760], [5610, 3760], [6100, 3760], [6730, 3760],
    [480, 7210], [835, 7210],
];
// Which spots each floor uses; numbers are floor * 100 + n.
const floorSpots = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [0, 1, 2, 3, 4, 5, 8, 9], [8, 9]];

// Spot of the cabinet closest to each room anchor, picked by hand; the real ranking is the server's job.
// Without that spot on a floor, the floor's first cabinet stands in.
const nearestSpot = [0, 0, 9, 9, 4, 5, 7];

const unitStates: Partial<Record<number, Partial<Record<number, CompartmentStatus>>>> = {
    1: { 1: 'taken', 2: 'taken', 5: 'taken' },
    3: { 4: 'out_of_service' },
    10: Object.fromEntries(Array.from({ length: 12 }, (_, index) => [index + 1, 'taken'])),
    101: { 1: 'taken', 2: 'taken', 3: 'taken', 4: 'taken', 5: 'taken', 6: 'taken', 8: 'out_of_service', 9: 'taken' },
    102: { 1: 'taken', 2: 'taken' },
    201: { 3: 'taken' },
};

function unitsForFloor(level: number): LockerUnit[] {
    return floorSpots[level].map((spot, index) => {
        const number = level * 100 + index + 1;
        const [x, y] = unitAnchors[spot];
        return { id: `u${number}`, floor_id: `f${level}`, number, x, y, compartments: doors(number, 12, unitStates[number]) };
    });
}

function roomsForFloor(level: number, labels: string[], floorUnits: LockerUnit[]): MapRoom[] {
    return labels.map((label, index) => {
        const spotIndex = floorSpots[level].indexOf(nearestSpot[index]);
        const nearest = floorUnits[Math.max(spotIndex, 0)];
        const free = nearest.compartments.find(compartment => compartment.status === 'free');
        return {
            id: `r${label}`, label, floor_id: `f${level}`, x: roomAnchors[index][0], y: roomAnchors[index][1],
            suggestion: free ? { unit_id: nearest.id, locker_id: free.id, crossed_floor: false } : null,
            nearby_unit_ids: [nearest.id, ...floorUnits.filter(unit => unit !== nearest).map(unit => unit.id)],
        };
    });
}

export function demoLockerMap(): LockerMap {
    const unitsByFloor = roomLabels.map((_, level) => unitsForFloor(level));
    return {
        school_year: { id: 'y1', label: '2027/28', price_cents: 2000, currency: 'EUR' },
        pupil: { id: 'p1', first_name: 'Jonas', class_label: '6A' },
        classroom_id: 'r007',
        floors: [
            { id: 'f0', label: 'Erdgeschoss', level: 0, plan: '/assets/plans/hwg-floor-plan-eg.png' },
            { id: 'f1', label: '1. Obergeschoss', level: 1, plan: '/assets/plans/hwg-floor-plan-1g.png' },
            { id: 'f2', label: '2. Obergeschoss', level: 2, plan: '/assets/plans/hwg-floor-plan-2g.png' },
            { id: 'f3', label: '3. Obergeschoss', level: 3, plan: '/assets/plans/hwg-floor-plan-3g.png' },
        ],
        rooms: roomLabels.flatMap((labels, level) => roomsForFloor(level, labels, unitsByFloor[level])),
        units: unitsByFloor.flat(),
        hold: null,
    };
}

/** The same map with the server suggesting `lockerId` (in `unitId`) for `roomId`. */
export function withSuggestion(map: LockerMap, roomId: string, unitId: string, lockerId: string, crossedFloor: boolean): LockerMap {
    return {
        ...map,
        rooms: map.rooms.map(room => (room.id === roomId
            ? { ...room, suggestion: { unit_id: unitId, locker_id: lockerId, crossed_floor: crossedFloor } }
            : room)),
    };
}

/** The same map after another family took `lockerId` in the meantime. */
export function withTaken(map: LockerMap, lockerId: string): LockerMap {
    return {
        ...map,
        units: map.units.map(unit => ({
            ...unit, compartments: unit.compartments.map(c => (c.id === lockerId ? { ...c, status: 'taken' as const } : c)),
        })),
    };
}

/** The same map once the pupil holds `lockerId`. */
export function withHold(map: LockerMap, lockerId: string, expiresAt: string): LockerMap {
    return {
        ...map,
        hold: { id: 'h1', locker_id: lockerId, expires_at: expiresAt },
        units: map.units.map(unit => ({
            ...unit, compartments: unit.compartments.map(c => (c.id === lockerId ? { ...c, status: 'held_by_pupil' as const } : c)),
        })),
    };
}
