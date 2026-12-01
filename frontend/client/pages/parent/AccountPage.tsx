import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { allauth } from '../../api/allauth';
import { getOverview, Overview } from '../../api/portal';
import { Brand } from '../../components/ParentBrand';
import '../ParentPortalPrototype.css';
import '../BookingPanelPrototype.css';
import './Dashboard.css';
import AccountMenu from './AccountMenu';
import { LoginState } from './LoginPage';
import { BookingsPanel, ChildrenList } from './OverviewPanels';

export default function AccountPage() {
    const navigate = useNavigate();
    const [overview, setOverview] = useState<Overview>();
    const [error, setError] = useState<string>();
    const [signingOut, setSigningOut] = useState(false);

    useEffect(() => {
        getOverview().then(result => {
            if (result.kind === 'ok') setOverview(result.overview);
            else if (result.kind === 'signed-out') navigate('/anmelden', { replace: true, state: { from: '/konto' } satisfies LoginState });
            else setError('Deine Übersicht konnte nicht geladen werden. Bitte versuche es später erneut.');
        });
    }, [navigate]);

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
            {error && <p role="alert" className="pp-notice pp-notice-error">{error}</p>}
            {overview && <div className="pp-management-layout">
                <ChildrenList items={overview.children} />
                <BookingsPanel overview={overview} />
            </div>}
        </main>
    </div>;
}
