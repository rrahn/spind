import React, { useEffect, useRef, useState } from 'react';
import { Child, changeChildClass } from '../../api/portal';
import ClassPicker, { useClassOptions } from './ClassPicker';

type Form = { year_id: string; class_id: string };

export default function ChangeChildClassDialog({
    child,
    onClose,
    onSaved,
}: {
    child: Child;
    onClose: () => void;
    onSaved: () => void;
}) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [form, setForm] = useState<Form>({ year_id: '', class_id: child.class_id ?? '' });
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

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        setSubmitting(true);
        setError(undefined);
        const result = await changeChildClass(child.id, form.class_id || null);
        setSubmitting(false);
        if (result.kind === 'ok') {
            dialog.current?.close();
            onSaved();
        } else if (result.kind === 'invalid') {
            setError('Die gewählte Klasse ist nicht mehr verfügbar. Bitte wähle die Klasse erneut.');
            const loaded = await loadOptions();
            if (loaded) setForm(current => ({ ...current, year_id: loaded[0]?.id ?? '', class_id: '' }));
        } else {
            setError('Die Klasse konnte nicht geändert werden. Bitte versuche es später erneut.');
        }
    }

    return <dialog ref={dialog} className="pp-dialog" aria-labelledby="pp-change-child-class-heading" onClose={onClose}>
        <form onSubmit={submit}>
            <h2 id="pp-change-child-class-heading">Klasse ändern</h2>
            <p>{child.first_name} {child.last_name}</p>
            <ClassPicker
                idPrefix="pp-change-child-class"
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
