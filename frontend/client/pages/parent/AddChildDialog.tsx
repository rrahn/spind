import React, { useRef, useState } from 'react';
import { addChild } from '../../api/portal';
import ClassPicker, { useClassOptions } from './ClassPicker';

type Form = { first_name: string; last_name: string; year_id: string; class_id: string };
const empty: Form = { first_name: '', last_name: '', year_id: '', class_id: '' };

export default function AddChildDialog({ onAdded }: { onAdded: () => void }) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [form, setForm] = useState<Form>(empty);
    const { years, optionsUnavailable, loadOptions } = useClassOptions();
    const [error, setError] = useState<string>();
    const [submitting, setSubmitting] = useState(false);

    function open() {
        setForm(empty);
        setError(undefined);
        dialog.current?.showModal();
        loadOptions().then(loaded => {
            if (loaded) setForm(current => ({ ...current, year_id: loaded[0]?.id ?? '', class_id: '' }));
        });
    }

    const update = (field: 'first_name' | 'last_name') => (event: React.ChangeEvent<HTMLInputElement>) =>
        setForm({ ...form, [field]: event.target.value });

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
            loadOptions().then(loaded => {
                if (loaded) setForm(current => ({ ...current, year_id: loaded[0]?.id ?? '', class_id: '' }));
            });
        } else if (result.kind === 'invalid') {
            setError('Bitte prüfe Vor- und Nachnamen.');
        } else {
            setError('Das Kind konnte nicht angelegt werden. Bitte versuche es später erneut.');
        }
    }

    return <>
        <button type="button" className="pp-primary pp-add-child" onClick={open} disabled={submitting}>Kind hinzufügen</button>
        <dialog ref={dialog} className="pp-dialog" aria-labelledby="pp-add-child-heading">
            <form onSubmit={submit}>
                <h2 id="pp-add-child-heading">Kind hinzufügen</h2>
                <label>Vorname<input name="first_name" required maxLength={100} value={form.first_name} onChange={update('first_name')} /></label>
                <label>Nachname<input name="last_name" required maxLength={100} value={form.last_name} onChange={update('last_name')} /></label>
                <ClassPicker
                    idPrefix="pp-add-child"
                    years={years}
                    optionsUnavailable={optionsUnavailable}
                    yearId={form.year_id}
                    classId={form.class_id}
                    describedBy="pp-add-child-class-note"
                    onYearChange={yearId => setForm(current => ({ ...current, year_id: yearId, class_id: '' }))}
                    onClassChange={class_id => setForm(current => ({ ...current, class_id }))}
                />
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
