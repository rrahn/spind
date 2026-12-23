import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { checkPayment } from '../../api/lockerMap';
import { Brand } from '../../components/ParentBrand';
import { AccountState } from './AccountPage';
import { LoginState } from './LoginPage';
import { BOOKED_NOTICE, PaymentResultWatch, PaymentState, watchPaymentResult } from './paymentResult';
import './Portal.css';
import '../../components/locker/LockerPicker.css';

const MESSAGES = {
    checking: 'Deine Zahlung wird geprüft …',
    pending: 'Wir warten noch auf die Bestätigung des Zahlungsdienstes. Das dauert meist nur wenige Sekunden. Das Fach bleibt so lange für dich reserviert.',
    failed: 'Die Zahlung wurde abgelehnt. Es wurde nichts abgebucht. Du kannst es mit einer anderen Karte erneut versuchen, solange die Reservierung läuft.',
    closed: 'Die Reservierung ist abgelaufen. Es wurde nichts abgebucht. Bitte wähle das Fach erneut aus.',
    'provider-unavailable': 'Der Zahlungsdienst ist gerade nicht erreichbar. Deine Zahlung geht nicht verloren. Bitte prüfe gleich noch einmal.',
    'not-found': 'Diese Zahlung wurde nicht gefunden.',
    error: 'Der Zahlungsstatus konnte nicht geladen werden. Bitte versuche es erneut.',
} as const;

function Actions({ payment, onRefresh }: { payment: PaymentState; onRefresh: () => void }) {
    const recheck = <button type="button" className="pp-primary" onClick={onRefresh} disabled={payment.busy}>
        {payment.busy ? 'Wird geprüft …' : payment.view === 'pending' ? 'Status aktualisieren' : 'Erneut prüfen'}
    </button>;
    switch (payment.view) {
    case 'checking':
        return null;
    case 'pending':
    case 'provider-unavailable':
    case 'error':
        return <>{recheck}</>;
    case 'failed':
        return <>
            <Link className="pp-text" to="/konto">Zur Übersicht</Link>
            <button type="button" className="pp-primary" onClick={() => payment.checkoutUrl && window.location.assign(payment.checkoutUrl)}>
                Erneut bezahlen
            </button>
        </>;
    case 'closed':
        return <Link className="pp-primary" to="/konto">Fach neu wählen</Link>;
    case 'not-found':
        return <Link className="pp-primary" to="/konto">Zur Übersicht</Link>;
    }
}

export default function PaymentResultPage() {
    const { attemptId = '' } = useParams();
    const navigate = useNavigate();
    const [payment, setPayment] = useState<PaymentState>({ view: 'checking', busy: true });
    const watchRef = useRef<PaymentResultWatch | undefined>(undefined);

    useEffect(() => {
        const watch = watchPaymentResult({
            check: () => checkPayment(attemptId),
            booked: () => navigate('/konto', { replace: true, state: { notice: BOOKED_NOTICE } satisfies AccountState }),
            signIn: () => navigate('/anmelden', { replace: true, state: { from: `/konto/zahlung/${attemptId}` } satisfies LoginState }),
            onChange: setPayment,
            later: (callback, ms) => {
                const timer = window.setTimeout(callback, ms);
                return () => window.clearTimeout(timer);
            },
        });
        watchRef.current = watch;
        watch.refresh();
        return () => watch.dispose();
    }, [attemptId, navigate]);

    const problem = payment.view !== 'checking' && payment.view !== 'pending';
    return <div className="pp-root lp-root">
        <header className="pp-header">
            <Brand />
            <Link to="/konto" className="lp-back">← Zur Übersicht</Link>
        </header>
        <main className="lp-main lp-summary-main">
            <section className="lp-summary" aria-labelledby="payment-result-heading">
                <p className="pp-eyebrow">SCHLIESSFACH BUCHEN</p>
                <h1 id="payment-result-heading">Bezahlung</h1>
                <p role={problem ? 'alert' : 'status'} className={problem ? 'pp-notice pp-notice-error' : 'pp-notice'}>
                    {MESSAGES[payment.view]}
                </p>
                <div className="lp-summary-actions">
                    <Actions payment={payment} onRefresh={() => watchRef.current?.refresh()} />
                </div>
            </section>
        </main>
    </div>;
}
