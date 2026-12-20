import React, { useEffect, useRef, useState } from 'react';
import { Child, updateChild } from '../../api/portal';
import ClassPicker, { useClassOptions } from './ClassPicker';

type Form = { first_name: string; last_name: string; year_id: string; class_id: string };

export default function EditChildDialog({
    child,
    onClose,
    onSaved,
}: {
    child: Child;
    onClose: () => void;
    onSaved: () => void;
}) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [form, setForm] = useState<Form>({
        first_name: child.first_name, last_name: child.last_name, year_id: '', class_id: child.class_id ?? '',
    });
    const { years, optionsUnavailable, loadOptions } = useClassOptions();
    const [error, setError] = useState<string>();
    const [submitting, setSubmitting] = useState(false);

    useEffect(() => {
        if (!dialog.current?.open) dialog.current?.showModal();
        loadOptions().then(loaded => {
            if (!loaded) return;
            const selectedYear = loaded.find(year => year.classes.some(group => group.id === child.class_id));
            setForm(current => ({ ...current, year_id: selectedYear?.id ?? loaded[0]?.id ?? '' }));
        });
    }, [child.class_id, loadOptions]);

    const validClass = !form.class_id || years?.some(year => year.classes.some(group => group.id === form.class_id)) === true;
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
        const result = await updateChild(child.id, { first_name: firstName, last_name: lastName, class_id: form.class_id || null });
        setSubmitting(false);
        if (result.kind === 'ok') {
            dialog.current?.close();
            onSaved();
        } else if (result.kind === 'invalid' && form.class_id) {
            setError('Die gewählte Klasse ist nicht mehr verfügbar. Bitte wähle die Klasse erneut.');
            const loaded = await loadOptions();
            if (loaded) setForm(current => ({ ...current, year_id: loaded[0]?.id ?? '', class_id: '' }));
        } else if (result.kind === 'invalid') {
            setError('Die Angaben konnten nicht gespeichert werden. Bitte prüfe Vor- und Nachnamen oder lade die Seite neu.');
        } else {
            setError('Die Angaben konnten nicht gespeichert werden. Bitte versuche es später erneut.');
        }
    }

    return <dialog ref={dialog} className="pp-dialog" aria-labelledby="pp-edit-child-heading" onClose={onClose}>
        <form onSubmit={submit}>
            <h2 id="pp-edit-child-heading">Angaben zu {child.first_name} bearbeiten</h2>
            <label>Vorname<input name="first_name" required maxLength={100} value={form.first_name} onChange={update('first_name')} /></label>
            <label>Nachname<input name="last_name" required maxLength={100} value={form.last_name} onChange={update('last_name')} /></label>
            <ClassPicker
                idPrefix="pp-edit-child"
                years={years}
                optionsUnavailable={optionsUnavailable}
                yearId={form.year_id}
                classId={form.class_id}
                currentClassLabel={child.class_label}
                onYearChange={year_id => setForm(current => ({ ...current, year_id, class_id: '' }))}
                onClassChange={class_id => setForm(current => ({ ...current, class_id }))}
            />
            {error && <p role="alert" className="pp-notice pp-notice-error">{error}</p>}
            <div className="pp-dialog-actions">
                <button type="button" className="pp-text" onClick={() => dialog.current?.close()}>Abbrechen</button>
                <button type="submit" className="pp-primary" disabled={submitting || years === undefined || !validClass}>
                    {submitting ? 'Wird gespeichert …' : 'Speichern'}
                </button>
            </div>
        </form>
    </dialog>;
}
