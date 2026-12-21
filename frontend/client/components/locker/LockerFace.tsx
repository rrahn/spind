import React from 'react';
import { Compartment, CompartmentStatus, LockerUnit } from '../../api/lockerMap';

// Unit numbers are floor * 100 + n, shown with three digits: 001 (EG), 101 (1. OG), ...
export const unitLabel = (unit: number) => String(unit).padStart(3, '0');
export const compartmentLabel = (unit: number, compartment: number) => `${unitLabel(unit)}-${String(compartment).padStart(2, '0')}`;

// Units of 9 are 3 × 3 key lockers, units of 10 are 2 × 5 combination lockers (as in the legacy plan).
const columns = (count: number) => (count % 3 === 0 ? 3 : 2);

const STATUS_TEXT: Record<CompartmentStatus, string> = {
    free: 'frei', taken: 'belegt', out_of_service: 'nicht verfügbar', held_by_pupil: 'deins',
};

function Icon({ status, selected }: { status: CompartmentStatus; selected: boolean }) {
    if (selected || status === 'held_by_pupil') {
        return <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>;
    }
    if (status === 'taken') {
        return <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="7" rx="1.5" fill="currentColor" /><path d="M5.5 7V5a2.5 2.5 0 015 0v2" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>;
    }
    if (status === 'out_of_service') {
        return <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>;
    }
    return null;
}

type Props = {
    unit: LockerUnit;
    floorName: string;
    selectedId?: string;
    /** Compartment that was just lost to another family, briefly flagged. */
    lostId?: string;
    locked: boolean;
    highlighted: boolean;
    onSelect: (compartment: Compartment) => void;
};

export default function LockerFace({ unit, floorName, selectedId, lostId, locked, highlighted, onSelect }: Props) {
    const free = unit.compartments.filter(c => c.status === 'free').length;
    return <article id={`lp-unit-${unit.number}`} className={`lp-face-card${highlighted ? ' lp-face-card-highlighted' : ''}`}>
        <header className="lp-face-head">
            <div>
                <h3>Schrank {unitLabel(unit.number)}</h3>
                <p>{floorName}</p>
            </div>
            <span className={free ? 'lp-free-count' : 'lp-free-count lp-free-count-none'}>{free ? `${free} frei` : 'ausgebucht'}</span>
        </header>
        <div className="lp-face" style={{ gridTemplateColumns: `repeat(${columns(unit.compartments.length)}, 1fr)`, '--lp-columns': columns(unit.compartments.length) } as React.CSSProperties}>
            {unit.compartments.map(compartment => {
                const selected = compartment.id === selectedId;
                const selectable = compartment.status === 'free' && !locked;
                const label = compartmentLabel(unit.number, compartment.compartment);
                const classes = ['lp-door', `lp-door-${compartment.status}`];
                if (selected) classes.push('lp-door-selected');
                if (compartment.id === lostId) classes.push('lp-door-lost');
                return <button key={compartment.id} type="button" className={classes.join(' ')}
                    disabled={!selectable && !selected} aria-pressed={selected}
                    aria-label={`Fach ${label}, ${selected ? 'ausgewählt' : STATUS_TEXT[compartment.status]}`}
                    onClick={() => onSelect(compartment)}>
                    <span className="lp-door-number">{compartment.compartment}</span>
                    <span className="lp-door-state"><Icon status={compartment.status} selected={selected} />
                        {selected ? 'gewählt' : compartment.status === 'free' ? '' : STATUS_TEXT[compartment.status]}</span>
                </button>;
            })}
        </div>
    </article>;
}
