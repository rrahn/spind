import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { allauth } from '../../api/allauth';
import { Child, getOverview, Overview } from '../../api/portal';
import { Brand } from '../../components/ParentBrand';
import './Portal.css';
import './Bookings.css';
import './Dashboard.css';
import AccountMenu from './AccountMenu';
import { LoginState } from './LoginPage';
import { BookingsPanel, ChildrenList } from './OverviewPanels';
import EditChildDialog from './EditChildDialog';

export type AccountState = { notice?: string } | null;

export default function AccountPage() {
    const navigate = useNavigate();
    const notice = (useLocation().state as AccountState)?.notice;
    const [overview, setOverview] = useState<Overview>();
    const [error, setError] = useState<string>();
    const [signingOut, setSigningOut] = useState(false);
    const [forbidden, setForbidden] = useState(false);
    const [editingChild, setEditingChild] = useState<Child>();
    const overviewRequest = useRef(0);

    const loadOverview = useCallback(() => {
        const request = ++overviewRequest.current;
        getOverview().then(result => {
            if (request !== overviewRequest.current) return;
            if (result.kind === 'ok') setOverview(result.overview);
            else if (result.kind === 'forbidden') setForbidden(true);
            else if (result.kind === 'signed-out') navigate('/anmelden', { replace: true, state: { from: '/konto' } satisfies LoginState });
            else setError('Deine Übersicht konnte nicht geladen werden. Bitte versuche es später erneut.');
        });
    }, [navigate]);

    useEffect(loadOverview, [loadOverview]);

    // The reconciler can book a payment whose fresh code is still being made; refresh until no code is pending.
    const codePending = overview?.current_bookings.some(booking => booking.code_status === 'pending');
    useEffect(() => {
        if (!codePending) return;
        const timer = window.setTimeout(loadOverview, 3000);
        return () => window.clearTimeout(timer);
    }, [overview, codePending, loadOverview]);

    async function signOut() {
        setSigningOut(true);
        setError(undefined);
        const response = await allauth.logout();
        setSigningOut(false);
        if (response.status === 401) navigate('/anmelden', { replace: true, state: { notice: 'Du bist abgemeldet.' } satisfies LoginState });
        else setError('Die Abmeldung ist fehlgeschlagen. Bitte versuche es erneut.');
    }

    const guardian = overview?.guardian;
    return <div className="pp-root pp-variant-B">
        <header className="pp-header">
            <Brand />
            {guardian && <AccountMenu firstName={guardian.first_name} fullName={`${guardian.first_name} ${guardian.last_name}`.trim() || guardian.email}
                email={guardian.email} signingOut={signingOut} onSignOut={signOut} />}
        </header>
        <main className="pp-dashboard">
            {notice && <p role="status" className="pp-notice">{notice}</p>}
            {error && <p role="alert" className="pp-notice pp-notice-error">{error}</p>}
            {forbidden && <section className="pp-notice">
                <p>Mit diesem Konto ist das Elternportal nicht verfügbar. Bitte melde dich ab und mit deinem bestätigten Elternkonto an.</p>
                <button type="button" className="pp-primary" onClick={signOut} disabled={signingOut}>{signingOut ? 'Wird abgemeldet …' : 'Abmelden'}</button>
            </section>}
            {overview && <div className="pp-management-layout">
                <ChildrenList items={overview.children} onChildAdded={loadOverview} onEditChild={setEditingChild} />
                <BookingsPanel overview={overview} onEditChild={setEditingChild} />
            </div>}
            {editingChild && <EditChildDialog
                key={editingChild.id}
                child={editingChild}
                onClose={() => setEditingChild(undefined)}
                onSaved={loadOverview}
            />}
        </main>
    </div>;
}
