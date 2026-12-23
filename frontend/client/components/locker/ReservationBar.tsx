import React, { useEffect, useRef, useState } from 'react';
import { ActiveHold } from '../../api/lockerMap';

export type Selection = { label: string; place: string };

type Props = {
    childName: string;
    price: string;
    selection?: Selection;
    hold?: ActiveHold & Selection;
    busy: boolean;
    onReserve: () => void;
    onRelease: () => void;
    onPay: () => void;
    onRefresh: () => void;
    onExpired: () => void;
};

const noop = () => undefined;

const time = (iso: string) => new Date(iso).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });

function useMinutesLeft(expiresAt: string | undefined, onExpired: () => void): { minutes: number | undefined; over: boolean } {
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        if (!expiresAt) return undefined;
        const tick = () => setNow(Date.now());
        // A new hold must not be measured against the clock of an earlier one.
        const first = window.setTimeout(tick, 0);
        const timer = window.setInterval(tick, 15000);
        return () => { window.clearTimeout(first); window.clearInterval(timer); };
    }, [expiresAt]);
    const expired = useRef(onExpired);
    expired.current = onExpired;
    const left = expiresAt ? new Date(expiresAt).getTime() - now : undefined;
    const over = left !== undefined && left <= 0;
    useEffect(() => { if (over) expired.current(); }, [over]);
    // Round down so the guardian never sees more time than the server grants.
    return { minutes: left === undefined ? undefined : Math.max(0, Math.floor(left / 60000)), over };
}

/** Tapping a compartment only selects it; this bar is where the guardian commits. */
export default function ReservationBar({ childName, price, selection, hold, busy, onReserve, onRelease, onPay, onRefresh, onExpired }: Props) {
    // A hold with a pending payment ends only with SumUp's answer, so its deadline does not expire it locally.
    const { minutes, over } = useMinutesLeft(hold?.expires_at, hold?.payment_pending ? noop : onExpired);
    if (hold?.payment_pending) {
        // SumUp accepts no payment after the deadline, so only the status can still be checked.
        const payable = !over;
        return <aside className="lp-bar lp-bar-held" aria-live="polite">
            <div className="lp-bar-summary">
                <span className="lp-bar-eyebrow">Zahlung für {childName} läuft · Wir buchen das Fach, sobald SumUp die Zahlung bestätigt.</span>
                <strong>Fach {hold.label}</strong>
                <span>{hold.place} · {price}</span>
            </div>
            <div className="lp-bar-actions">
                <button type="button" className={payable ? 'pp-text' : 'pp-primary'} onClick={onRefresh} disabled={busy}>Status aktualisieren</button>
                {payable && <button type="button" className="pp-primary" onClick={onPay} disabled={busy}>Zur Bezahlung</button>}
            </div>
        </aside>;
    }
    if (hold) {
        return <aside className="lp-bar lp-bar-held" aria-live="polite">
            <div className="lp-bar-summary">
                <span className="lp-bar-eyebrow">Für {childName} reserviert bis {time(hold.expires_at)} · {minutes ? `noch ${minutes} Min.` : 'läuft gleich ab'}</span>
                <strong>Fach {hold.label}</strong>
                <span>{hold.place} · {price}</span>
            </div>
            <div className="lp-bar-actions">
                <button type="button" className="pp-text" onClick={onRelease} disabled={busy}>Reservierung aufheben</button>
                <button type="button" className="pp-primary" onClick={onPay} disabled={busy}>Weiter zur Bezahlung</button>
            </div>
        </aside>;
    }
    return <aside className="lp-bar" aria-live="polite">
        <div className="lp-bar-summary">
            {selection ? <>
                <span className="lp-bar-eyebrow">Deine Auswahl für {childName}</span>
                <strong>Fach {selection.label}</strong>
                <span>{selection.place} · {price}</span>
            </> : <>
                <span className="lp-bar-eyebrow">Noch kein Fach gewählt</span>
                <span>Tippe auf ein freies Fach.</span>
            </>}
        </div>
        <div className="lp-bar-actions">
            <button type="button" className="pp-primary" onClick={onReserve} disabled={!selection || busy}>
                {busy ? 'Wird reserviert …' : 'Schließfach reservieren'}
            </button>
        </div>
    </aside>;
}
