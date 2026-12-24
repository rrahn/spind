import type { CompartmentStatus, LockerMap, LockerUnit, MapRoom } from './lockerMap';

const doors = (unit: number, size: number, states: Partial<Record<number, CompartmentStatus>> = {}) =>
    Array.from({ length: size }, (_, index) => ({
        id: `l${unit}-${index + 1}`, compartment: index + 1, status: states[index + 1] ?? 'free',
    }));

// Every floor starts from the EG placement; per-floor adjustments replace these anchors later.
// A room anchor is its door's midpoint on the wall's outer face; 101 opens below the plan's bottom-left block.
const roomAnchors = [[470, 3156], [1415, 3156], [1600, 9839], [2735, 7843], [4435, 7843], [5565, 7843], [7830, 7843]];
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
// Without that spot on a floor, cabinets rank by weighted plan distance alone; full cabinets are skipped.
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

// Same weighting as the server's ProximityCost: vertical plan distance counts 0.6.
function planDistance(unit: LockerUnit, x: number, y: number): number {
    return Math.hypot(unit.x - x, (unit.y - y) * 0.6);
}

function roomsForFloor(level: number, labels: string[], floorUnits: LockerUnit[]): MapRoom[] {
    return labels.map((label, index) => {
        const nearest: LockerUnit | undefined = floorUnits[floorSpots[level].indexOf(nearestSpot[index])];
        const [x, y] = roomAnchors[index];
        const others = floorUnits.filter(unit => unit !== nearest)
            .sort((a, b) => planDistance(a, x, y) - planDistance(b, x, y) || a.number - b.number);
        return {
            id: `r${label}`, label, floor_id: `f${level}`, x, y,
            suggestion: null,
            nearby_unit_ids: [...(nearest ? [nearest] : []), ...others].map(unit => unit.id),
        };
    });
}

/**
 * Points every room whose suggestion is missing or no longer free at the first free locker, like the server:
 * same-floor units in `nearby_unit_ids` order first, then other floors by floors away, plan distance and number.
 */
function refreshSuggestions(map: LockerMap): LockerMap {
    const free = new Set(map.units.flatMap(unit => unit.compartments).filter(c => c.status === 'free').map(c => c.id));
    const level = (floorId: string) => map.floors.find(floor => floor.id === floorId)?.level ?? 0;
    return {
        ...map,
        rooms: map.rooms.map(room => {
            if (room.suggestion && free.has(room.suggestion.locker_id)) return room;
            const floorsAway = (unit: LockerUnit) => Math.abs(level(unit.floor_id) - level(room.floor_id));
            const ranked = [
                ...room.nearby_unit_ids.map(id => map.units.find(unit => unit.id === id)).filter((unit): unit is LockerUnit => unit !== undefined),
                ...map.units.filter(unit => unit.floor_id !== room.floor_id)
                    .sort((a, b) => floorsAway(a) - floorsAway(b)
                        || planDistance(a, room.x, room.y) - planDistance(b, room.x, room.y)
                        || a.number - b.number),
            ];
            const unit = ranked.find(candidate => candidate.compartments.some(c => free.has(c.id)));
            const locker = unit?.compartments.find(c => free.has(c.id));
            return {
                ...room,
                suggestion: unit && locker ? { unit_id: unit.id, locker_id: locker.id, crossed_floor: unit.floor_id !== room.floor_id } : null,
            };
        }),
    };
}

export function demoLockerMap(): LockerMap {
    const unitsByFloor = roomLabels.map((_, level) => unitsForFloor(level));
    return refreshSuggestions({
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
    });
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
    return refreshSuggestions({
        ...map,
        units: map.units.map(unit => ({
            ...unit, compartments: unit.compartments.map(c => (c.id === lockerId ? { ...c, status: 'taken' as const } : c)),
        })),
    });
}

/** The same map once the pupil holds `lockerId`. */
export function withHold(map: LockerMap, lockerId: string, expiresAt: string, paymentPending = false): LockerMap {
    return refreshSuggestions({
        ...map,
        hold: { id: 'h1', locker_id: lockerId, expires_at: expiresAt, payment_pending: paymentPending },
        units: map.units.map(unit => ({
            ...unit, compartments: unit.compartments.map(c => (c.id === lockerId ? { ...c, status: 'held_by_pupil' as const } : c)),
        })),
    });
}
