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

export default function FloorPlan({ plan, title, rooms, units, classroomId, classLabel, browsedRoomId, onUnit, onRoom }: Props) {
    const [failedPlan, setFailedPlan] = useState<string>();
    const missing = !plan || failedPlan === plan;
    const positionedUnits = units.filter(unit => unit.x && unit.y);
    const dense = positionedUnits.some((unit, index) => positionedUnits.slice(index + 1).some(other =>
        Math.abs(unit.y - other.y) < 600 && Math.abs(unit.x - other.x) < 450,
    ));
    // Rooms behind the plan's bottom edge (y > 10000) need a strip below the artwork for their label.
    const overflowBelow = rooms.some(room => room.y > 10000);

    return <div className={`lp-plan-wrap${!missing && dense ? ' lp-plan-dense' : ''}`}>
        {!missing && <>
            {dense && <p className="lp-plan-pan-hint">Für weitere Schränke den Plan seitlich verschieben.</p>}
            <div className="lp-plan-scroll">
                <div className={`lp-plan${overflowBelow ? ' lp-plan-overflow-below' : ''}`}>
                    <div className="lp-plan-canvas">
                        <img className="lp-plan-artwork" src={plan} alt={`Lageplan: ${title}`} onError={() => setFailedPlan(plan)} />
                        <div className="lp-plan-annotations">
                            {rooms.map(room => {
                                if (!room.x || !room.y) return null;
                                const isClassroom = room.id === classroomId;
                                const selected = room.id === browsedRoomId;
                                return <button key={room.id} type="button"
                                    className={`lp-room-marker${isClassroom ? ' lp-room-marker-classroom' : ''}${selected ? ' lp-room-marker-selected' : ''}`}
                                    style={{ left: percent(room.x), top: percent(room.y) }}
                                    aria-pressed={selected}
                                    aria-label={`Raum ${room.label}${isClassroom ? `, Klassenraum ${classLabel}` : ''}${selected ? ', ausgewählt' : ''}`}
                                    title={isClassroom ? `Klassenraum ${classLabel} · Raum ${room.label}` : `Raum ${room.label}`}
                                    onClick={() => onRoom(room.id)}>
                                    {room.label}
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
                </div>
            </div>
            <ul className="lp-plan-legend">
                {classroomId && <li><span className="lp-swatch lp-swatch-classroom" />Klassenraum {classLabel}</li>}
                <li><span className="lp-swatch lp-swatch-free">5</span>Schrank, Zahl = freie Fächer</li>
                <li><span className="lp-swatch lp-swatch-chosen">5</span>Schrank mit deinem Fach</li>
                <li><span className="lp-swatch lp-swatch-full">0</span>kein Fach frei</li>
            </ul>
        </>}
        {missing && <div className="lp-plan lp-plan-missing"><p>Für {title} gibt es noch keinen Lageplan. Die Schließfächer findest du unten.</p></div>}
    </div>;
}
