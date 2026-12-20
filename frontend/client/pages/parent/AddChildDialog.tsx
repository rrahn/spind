import React, { useRef, useState } from 'react';
import { addChild, ClassYearOption, getClassOptions } from '../../api/portal';

type Form = { first_name: string; last_name: string; year_id: string; class_id: string };
const empty: Form = { first_name: '', last_name: '', year_id: '', class_id: '' };

export default function AddChildDialog({ onAdded }: { onAdded: () => void }) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [form, setForm] = useState<Form>(empty);
    const [years, setYears] = useState<ClassYearOption[]>();
    const [optionsUnavailable, setOptionsUnavailable] = useState(false);
    const [error, setError] = useState<string>();
    const [submitting, setSubmitting] = useState(false);
    const optionsRequest = useRef(0);

    async function loadOptions() {
        const request = ++optionsRequest.current;
        setYears(undefined);
        setOptionsUnavailable(false);
        const result = await getClassOptions();
        if (request !== optionsRequest.current) return;
        const loaded = result.kind === 'ok' ? result.years : [];
        setOptionsUnavailable(result.kind !== 'ok');
        setYears(loaded);
        setForm(current => ({ ...current, year_id: loaded[0]?.id ?? '', class_id: '' }));
    }

    function open() {
        setForm(empty);
        setError(undefined);
        dialog.current?.showModal();
        loadOptions();
    }

    const update = (field: keyof Form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
        setForm({ ...form, [field]: event.target.value, ...(field === 'year_id' ? { class_id: '' } : {}) });

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        const firstName = form.first_name.trim();
        const lastName = form.last_name.trim();
        if (!firstName || !lastName) {
            setError('Bitte gib Vor- und Nachnamen ein.');
            return;
        }
        setSubmitting(true);
        setError(undefined);
        const result = await addChild({ first_name: firstName, last_name: lastName, class_id: form.class_id || null });
        setSubmitting(false);
        if (result.kind === 'ok') {
            dialog.current?.close();
            onAdded();
        } else if (result.kind === 'invalid' && form.class_id) {
            setError('Die gewählte Klasse ist nicht mehr verfügbar. Bitte wähle die Klasse erneut.');
            loadOptions();
        } else if (result.kind === 'invalid') {
            setError('Bitte prüfe Vor- und Nachnamen.');
        } else {
            setError('Das Kind konnte nicht angelegt werden. Bitte versuche es später erneut.');
        }
    }

    const classes = years?.find(year => year.id === form.year_id)?.classes ?? [];
    return <>
        <button type="button" className="pp-primary pp-add-child" onClick={open} disabled={submitting}>Kind hinzufügen</button>
        <dialog ref={dialog} className="pp-dialog" aria-labelledby="pp-add-child-heading">
            <form onSubmit={submit}>
                <h2 id="pp-add-child-heading">Kind hinzufügen</h2>
                <label>Vorname<input name="first_name" required maxLength={100} value={form.first_name} onChange={update('first_name')} /></label>
                <label>Nachname<input name="last_name" required maxLength={100} value={form.last_name} onChange={update('last_name')} /></label>
                {years === undefined && <p className="pp-form-note">Klassen werden geladen …</p>}
                {optionsUnavailable && <p className="pp-form-note">Die Klassen konnten nicht geladen werden. Du kannst das Kind trotzdem ohne Klasse anlegen.</p>}
                {!!years?.length && <>
                    <label>Schuljahr<select name="year_id" value={form.year_id} onChange={update('year_id')}>
                        {years.map(year => <option key={year.id} value={year.id}>{year.label}</option>)}
                    </select></label>
                    <label>Klasse<select name="class_id" value={form.class_id} onChange={update('class_id')} aria-describedby="pp-add-child-class-note">
                        <option value="">Klasse noch unbekannt</option>
                        {classes.map(group => <option key={group.id} value={group.id}>{group.label}</option>)}
                    </select></label>
                </>}
                <p id="pp-add-child-class-note" className="pp-form-note">Ein Schließfach kannst du erst buchen, wenn die Klasse bekannt ist.</p>
                {error && <p role="alert" className="pp-notice pp-notice-error">{error}</p>}
                <div className="pp-dialog-actions">
                    <button type="button" className="pp-text" onClick={() => dialog.current?.close()}>Abbrechen</button>
                    <button type="submit" className="pp-primary" disabled={submitting || years === undefined}>{submitting ? 'Wird gespeichert …' : 'Kind anlegen'}</button>
                </div>
            </form>
        </dialog>
    </>;
}
