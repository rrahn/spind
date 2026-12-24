import React, { useState } from 'react';
import { MapRoom } from '../../api/lockerMap';
import { unitLabel } from './LockerFace';

/** `chosen`: the unit holds the guardian's selected compartment. */
export type PlanUnit = { number: number; x: number; y: number; free: number; total: number; chosen: boolean };

type Props = {
    plan: string;
    title: string;
    rooms: MapRoom[];
    units: PlanUnit[];
    classroomId?: string;
    classLabel: string;
    browsedRoomId?: string;
    onUnit: (number: number) => void;
    onRoom: (roomId: string) => void;
};

const percent = (coordinate: number) => `${coordinate / 100}%`;

// Room boxes, as fractions of the plan width; keep in sync with `.lp-room-marker` in LockerPicker.css.
const ROOM_DEPTH = 0.055;

/** A room anchor is its door's midpoint on the wall's outer face; the box extends away from the corridor. */
const opensUpward = (room: MapRoom) => room.y < 5000;

export default function FloorPlan({ plan, title, rooms, units, classroomId, classLabel, browsedRoomId, onUnit, onRoom }: Props) {
    const [failedPlan, setFailedPlan] = useState<string>();
    const [aspect, setAspect] = useState<number>();
    const missing = !plan || failedPlan === plan;
    const positionedUnits = units.filter(unit => unit.x && unit.y);
    const dense = positionedUnits.some((unit, index) => positionedUnits.slice(index + 1).some(other =>
        Math.abs(unit.y - other.y) < 600 && Math.abs(unit.x - other.x) < 450,
    ));
    // Room boxes reaching past the artwork's bottom edge need a strip below it, in plan widths.
    const overflowBelow = aspect === undefined ? 0 : Math.max(0, ...rooms
        .filter(room => room.x && room.y && !opensUpward(room))
        .map(room => (room.y / 10000 - 1) * aspect + ROOM_DEPTH));

    return <div className={`lp-plan-wrap${!missing && dense ? ' lp-plan-dense' : ''}`}>
        {!missing && <>
            {dense && <p className="lp-plan-pan-hint">Für weitere Schränke den Plan seitlich verschieben.</p>}
            <div className="lp-plan-scroll">
                <div className="lp-plan">
                    <div className="lp-plan-canvas">
                        <img className="lp-plan-artwork" src={plan} alt={`Lageplan: ${title}`} onError={() => setFailedPlan(plan)}
                            onLoad={event => setAspect(event.currentTarget.naturalHeight / event.currentTarget.naturalWidth)} />
                        <div className="lp-plan-annotations">
                            {rooms.map(room => {
                                if (!room.x || !room.y) return null;
                                const isClassroom = room.id === classroomId;
                                const selected = room.id === browsedRoomId;
                                return <button key={room.id} type="button"
                                    className={`lp-room-marker ${opensUpward(room) ? 'lp-room-marker-up' : 'lp-room-marker-down'}${isClassroom ? ' lp-room-marker-classroom' : ''}${selected ? ' lp-room-marker-selected' : ''}`}
                                    style={{ left: percent(room.x), top: percent(room.y) }}
                                    aria-pressed={selected}
                                    aria-label={`Raum ${room.label}${isClassroom ? `, Klassenraum ${classLabel}` : ''}${selected ? ', ausgewählt' : ''}`}
                                    title={isClassroom ? `Klassenraum ${classLabel} · Raum ${room.label}` : `Raum ${room.label}`}
                                    onClick={() => onRoom(room.id)}>
                                    <span className="lp-room-marker-prefix">Raum</span>{room.label}
                                </button>;
                            })}
                            {positionedUnits.map(unit => <button key={unit.number} type="button"
                                className={`lp-unit-marker${unit.free ? '' : ' lp-unit-marker-full'}${unit.chosen ? ' lp-unit-marker-chosen' : ''}`}
                                style={{ left: percent(unit.x), top: percent(unit.y) }}
                                aria-label={`Schrank ${unitLabel(unit.number)}, ${unit.free} von ${unit.total} Fächern frei${unit.chosen ? ', enthält dein gewähltes Fach' : ''}`}
                                title={`Schrank ${unitLabel(unit.number)} · ${unit.free}/${unit.total} frei`}
                                onClick={() => onUnit(unit.number)}>
                                {unit.free}
                            </button>)}
                        </div>
                    </div>
                    {overflowBelow > 0 && <div className="lp-plan-overflow" style={{ height: `calc(${overflowBelow * 100}cqw + 8px)` }} />}
                </div>
            </div>
        </>}
        {missing && <div className="lp-plan lp-plan-missing"><p>Für {title} gibt es noch keinen Lageplan. Die Schließfächer findest du unten.</p></div>}
    </div>;
}
