import React from 'react';
import { MapFloor } from '../../api/lockerMap';

/** Short button label: EG, 1. OG, 1. UG; the full staff-maintained label is shown under the plan. */
export function floorShortName(level: number): string {
    if (level === 0) return 'EG';
    return level > 0 ? `${level}. OG` : `${-level}. UG`;
}

type Props = {
    floors: MapFloor[];
    selectedId: string;
    classroomFloorId: string;
    freeByFloor: Record<string, number>;
    onSelect: (floorId: string) => void;
};

/** All floors stay visible with their free lockers: a row on phones, a lift-style column (top floor up) on wide screens. */
export default function FloorSwitcher({ floors, selectedId, classroomFloorId, freeByFloor, onSelect }: Props) {
    return <nav className="lp-floors" aria-label="Stockwerk">
        {[...floors].sort((a, b) => a.level - b.level).map(floor => {
            const free = freeByFloor[floor.id] ?? 0;
            return <button key={floor.id} type="button" aria-pressed={floor.id === selectedId}
                className={`lp-floor${floor.id === selectedId ? ' lp-floor-selected' : ''}`} onClick={() => onSelect(floor.id)}>
                <strong>{floorShortName(floor.level)}</strong>
                <span>{free ? `${free} frei` : 'nichts frei'}</span>
                {floor.id === classroomFloorId && <em className="lp-floor-classroom" title="Klassenraum">Klasse</em>}
            </button>;
        })}
    </nav>;
}
