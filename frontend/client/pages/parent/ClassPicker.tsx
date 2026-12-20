import React, { useCallback, useRef, useState } from 'react';
import { ClassYearOption, getClassOptions } from '../../api/portal';

export function useClassOptions() {
    const [years, setYears] = useState<ClassYearOption[]>();
    const [optionsUnavailable, setOptionsUnavailable] = useState(false);
    const request = useRef(0);

    const loadOptions = useCallback(async () => {
        const currentRequest = ++request.current;
        setYears(undefined);
        setOptionsUnavailable(false);
        const result = await getClassOptions();
        if (currentRequest !== request.current) return undefined;
        const loaded = result.kind === 'ok' ? result.years : [];
        setOptionsUnavailable(result.kind !== 'ok');
        setYears(loaded);
        return loaded;
    }, []);

    return { years, optionsUnavailable, loadOptions };
}

type Props = {
    idPrefix: string;
    years: ClassYearOption[] | undefined;
    optionsUnavailable: boolean;
    yearId: string;
    classId: string;
    currentClassLabel?: string | null;
    describedBy?: string;
    onYearChange: (yearId: string) => void;
    onClassChange: (classId: string) => void;
};

export default function ClassPicker({
    idPrefix,
    years,
    optionsUnavailable,
    yearId,
    classId,
    currentClassLabel,
    describedBy,
    onYearChange,
    onClassChange,
}: Props) {
    const classes = years?.find(year => year.id === yearId)?.classes ?? [];
    const currentClassAvailable = years?.some(year => year.classes.some(group => group.id === classId));

    return <>
        {years === undefined && <p className="pp-form-note">Klassen werden geladen …</p>}
        {optionsUnavailable && <p className="pp-form-note">Die Klassen konnten nicht geladen werden. Du kannst trotzdem ohne Klasse fortfahren.</p>}
        {years?.length === 0 && !optionsUnavailable && <p className="pp-form-note">Für das Schuljahr sind noch keine Klassen hinterlegt. Bitte schau später noch einmal vorbei.</p>}
        {years?.length ? <label htmlFor={`${idPrefix}-year`}>Schuljahr<select
            id={`${idPrefix}-year`}
            name={`${idPrefix}-year`}
            value={yearId}
            onChange={event => onYearChange(event.target.value)}
        >
            {years.map(year => <option key={year.id} value={year.id}>{year.label}</option>)}
        </select></label> : null}
        {years !== undefined && <label htmlFor={`${idPrefix}-class`}>Klasse<select
            id={`${idPrefix}-class`}
            name={`${idPrefix}-class`}
            value={classId}
            aria-describedby={describedBy}
            onChange={event => onClassChange(event.target.value)}
        >
            <option value="">Klasse noch unbekannt</option>
            {classId && !currentClassAvailable && <option value={classId} disabled>{currentClassLabel ? `Aktuelle Klasse ${currentClassLabel} nicht auswählbar` : 'Bisherige Klasse nicht auswählbar'}</option>}
            {classes.map(group => <option key={group.id} value={group.id}>{group.label}</option>)}
        </select></label>}
    </>;
}
