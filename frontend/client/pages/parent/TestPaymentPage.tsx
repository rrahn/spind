import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { getOverview } from '../../api/portal';
import { Brand } from '../../components/ParentBrand';
import { LoginState } from './LoginPage';
import './Portal.css';
import '../../components/locker/LockerPicker.css';

// Stand-in for the provider's hosted checkout while PAYMENT_PROVIDER=fake. It never takes a payment.
export default function TestPaymentPage() {
    const { attemptId = '' } = useParams();
    const navigate = useNavigate();
    const [access, setAccess] = useState<'checking' | 'ok' | 'forbidden' | 'unavailable'>('checking');

    useEffect(() => {
        let current = true;
        getOverview().then(result => {
            if (!current) return;
            if (result.kind === 'signed-out') {
                navigate('/anmelden', { replace: true, state: { from: `/konto/testzahlung/${attemptId}` } satisfies LoginState });
            } else {
                setAccess(result.kind);
            }
        });
        return () => { current = false; };
    }, [attemptId, navigate]);

    return <div className="pp-root lp-root">
        <header className="pp-header">
            <Brand />
            <Link to="/konto" className="lp-back">← Zur Übersicht</Link>
        </header>
        <main className="lp-main lp-summary-main">
            {access === 'checking' && <p className="lp-loading">Testzahlung wird geladen …</p>}
            {access === 'forbidden' && <p role="alert" className="pp-notice pp-notice-error">Mit diesem Konto ist das Elternportal nicht verfügbar.</p>}
            {access === 'unavailable' && <p role="alert" className="pp-notice pp-notice-error">Die Testzahlung konnte nicht geladen werden. Bitte versuche es später erneut.</p>}
            {access === 'ok' && <section className="lp-summary" aria-labelledby="test-payment-heading">
                <p className="pp-eyebrow">TESTUMGEBUNG</p>
                <h1 id="test-payment-heading">Testzahlung – keine echte Zahlung</h1>
                <p>Diese Seite ersetzt in der Testumgebung die Bezahlseite des Zahlungsdienstes. Es wird kein Geld abgebucht.</p>
                <dl className="lp-summary-card">
                    <div><dt>Zahlungsvorgang</dt><dd><code>{attemptId}</code></dd></div>
                </dl>
                <p className="lp-summary-payment-note">Das Bestätigen von Zahlungen folgt in einem späteren Schritt.</p>
                <div className="lp-summary-actions">
                    <Link className="pp-text" to="/konto">Zurück zur Übersicht</Link>
                </div>
            </section>}
        </main>
    </div>;
}
