import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { getLockerMap, LockerMap, LockerMapResult, startCheckout } from '../../api/lockerMap';
import { Brand } from '../../components/ParentBrand';
import { compartmentLabel } from '../../components/locker/LockerFace';
import { CHECKOUT_ERRORS, CheckoutAction, checkoutAction, CheckoutState } from './checkout';
import { LoginState } from './LoginPage';
import './Portal.css';
import '../../components/locker/LockerPicker.css';

const price = (amount: number, currency: string) => (amount / 100).toLocaleString('de-DE', { style: 'currency', currency });
const deadline = (value: string) => new Date(value).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });

function Shell({ children }: { children: React.ReactNode }) {
    return <div className="pp-root lp-root">
        <header className="pp-header">
            <Brand />
            <Link to="/konto" className="lp-back">← Zur Übersicht</Link>
        </header>
        <main className="lp-main lp-summary-main">{children}</main>
    </div>;
}

function Failure({ message, pupilId }: { message: string; pupilId?: string }) {
    return <Shell>
        <p role="alert" className="pp-notice pp-notice-error">{message}</p>
        {pupilId
            ? <Link className="pp-primary" to={`/konto/schliessfach/${pupilId}`}>Zur Fächerauswahl</Link>
            : <Link className="pp-primary" to="/konto">Zur Übersicht</Link>}
    </Shell>;
}

function lockerDetails(map: LockerMap) {
    const hold = map.hold;
    if (!hold) return undefined;
    for (const unit of map.units) {
        const compartment = unit.compartments.find(candidate => candidate.id === hold.locker_id);
        if (!compartment) continue;
        const floor = map.floors.find(candidate => candidate.id === unit.floor_id);
        if (!floor) return undefined;
        return {
            hold,
            locker: compartmentLabel(unit.number, compartment.compartment),
            location: floor.label,
        };
    }
    return undefined;
}

export default function BookingSummaryPage() {
    const { pupilId = '' } = useParams();
    const navigate = useNavigate();
    const [snapshot, setSnapshot] = useState<{ pupilId: string; result: LockerMapResult }>();
    const [checkout, setCheckout] = useState<CheckoutState>({ pending: false });
    const checkoutRef = useRef<CheckoutAction | undefined>(undefined);

    useEffect(() => {
        const action = checkoutAction({
            start: startCheckout,
            open: url => window.location.assign(url),
            signIn: () => navigate('/anmelden', { replace: true, state: { from: window.location.pathname } satisfies LoginState }),
            onChange: setCheckout,
        });
        checkoutRef.current = action;
        setCheckout({ pending: false });
        return () => action.dispose();
    }, [navigate, pupilId]);

    useEffect(() => {
        let latestRequest = 0;
        let timer: number | undefined;

        async function refresh() {
            const request = ++latestRequest;
            const next = await getLockerMap(pupilId);
            if (request !== latestRequest) return;
            window.clearTimeout(timer);
            if (next.kind === 'signed-out') {
                navigate('/anmelden', {
                    replace: true,
                    state: { from: `/konto/schliessfach/${pupilId}/zusammenfassung` } satisfies LoginState,
                });
                return;
            }
            setSnapshot({ pupilId, result: next });
            const hold = next.kind === 'ok' ? next.map.hold : null;
            if (hold) {
                const remainingMs = Date.parse(hold.expires_at) - Date.now();
                // If the server still sees an active hold past the local deadline, retry without busy polling.
                timer = window.setTimeout(refresh, remainingMs > 0 ? remainingMs : 15000);
            }
        }

        function onVisibilityChange() {
            if (document.visibilityState === 'visible') refresh();
        }

        refresh();
        document.addEventListener('visibilitychange', onVisibilityChange);
        return () => {
            latestRequest++;
            window.clearTimeout(timer);
            document.removeEventListener('visibilitychange', onVisibilityChange);
        };
    }, [navigate, pupilId]);

    const result = snapshot?.pupilId === pupilId ? snapshot.result : undefined;
    if (!result) return <Shell><p className="lp-loading">Reservierung wird geladen …</p></Shell>;
    if (result.kind === 'closed') {
        return <Failure message="Für dieses Kind ist derzeit keine Schließfachbuchung möglich." />;
    }
    if (result.kind !== 'ok') {
        const text = result.kind === 'not-found'
            ? 'Dieses Kind wurde nicht gefunden.'
            : 'Die Reservierung konnte nicht geladen werden. Bitte versuche es erneut.';
        return <Failure message={text} pupilId={pupilId} />;
    }

    const { map } = result;
    const details = lockerDetails(map);
    if (!map.hold) return <Failure message="Es gibt keine aktive Reservierung. Wähle erst ein Fach aus." pupilId={pupilId} />;
    if (!details) return <Failure message="Die reservierte Schließfachposition konnte nicht geladen werden. Bitte gehe zurück zur Auswahl." pupilId={pupilId} />;

    return <Shell>
        <section className="lp-summary" aria-labelledby="lp-summary-heading">
            <p className="pp-eyebrow">SCHLIESSFACH BUCHEN · SCHULJAHR {map.school_year.label}</p>
            <h1 id="lp-summary-heading">Reservierungsübersicht</h1>
            <p>Prüfe deine Reservierung, bevor du mit der Bezahlung fortfährst.</p>
            <dl className="lp-summary-card">
                <div><dt>Kind</dt><dd>{map.pupil.first_name}</dd></div>
                <div><dt>Schließfach</dt><dd>{details.locker}</dd></div>
                <div><dt>Standort</dt><dd>{details.location}</dd></div>
                <div><dt>Buchungszeitraum</dt><dd>Schuljahr {map.school_year.label}</dd></div>
                <div><dt>Preis</dt><dd>{price(map.school_year.price_cents, map.school_year.currency)}</dd></div>
                <div>
                    <dt>Reserviert bis</dt>
                    <dd><time dateTime={details.hold.expires_at}>{deadline(details.hold.expires_at)}</time></dd>
                </div>
            </dl>
            <p className="lp-summary-payment-note">Mit „Bezahlen“ wirst du zur Bezahlseite weitergeleitet.</p>
            {checkout.error && <div role="alert" className="pp-notice pp-notice-error">
                <p>{CHECKOUT_ERRORS[checkout.error]}</p>
                {checkout.error === 'hold-gone' && <Link to={`/konto/schliessfach/${pupilId}`}>Zur Fächerauswahl</Link>}
            </div>}
            <div className="lp-summary-actions">
                <Link className="pp-text" to={`/konto/schliessfach/${pupilId}`}>Zurück zur Fächerauswahl</Link>
                <button type="button" className="pp-primary" disabled={checkout.pending} onClick={() => checkoutRef.current?.pay(details.hold.id)}>
                    {checkout.pending ? 'Weiterleitung …' : 'Bezahlen'}
                </button>
            </div>
        </section>
    </Shell>;
}
