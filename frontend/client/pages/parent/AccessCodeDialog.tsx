import React, { useEffect, useRef, useState } from 'react';
import { RevealAccessCodeResult, revealAccessCode } from '../../api/portal';

const MESSAGE: Record<Exclude<RevealAccessCodeResult['kind'], 'ok'>, string> = {
    'not-ready': 'Code nicht verfügbar. Bitte kontaktiere die Schule.',
    'signed-out': 'Deine Sitzung ist abgelaufen. Bitte melde dich erneut an.',
    unavailable: 'Code gerade nicht abrufbar. Später erneut versuchen.',
};

/** Fetches the code only while open; closing unmounts the dialog and forgets the code. */
export default function AccessCodeDialog({ bookingId, locker, onClose }: { bookingId: string; locker: string; onClose: () => void }) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [result, setResult] = useState<RevealAccessCodeResult>();

    useEffect(() => {
        if (!dialog.current?.open) dialog.current?.showModal();
        let active = true;
        revealAccessCode(bookingId).then(revealed => { if (active) setResult(revealed); });
        return () => { active = false; };
    }, [bookingId]);

    return <dialog ref={dialog} className="pp-dialog" aria-labelledby="pp-access-code-heading" onClose={onClose}>
        <h2 id="pp-access-code-heading">Dein Code</h2>
        <p>Schließfach {locker}</p>
        {!result && <p aria-live="polite">Code wird geladen …</p>}
        {result?.kind === 'ok' && <p className="pp-access-code" aria-live="polite">{result.code}</p>}
        {result && result.kind !== 'ok' && <p role="alert" className="pp-notice pp-notice-error">{MESSAGE[result.kind]}</p>}
        <div className="pp-dialog-actions">
            <button type="button" className="pp-primary" onClick={() => dialog.current?.close()}>Schließen</button>
        </div>
    </dialog>;
}
