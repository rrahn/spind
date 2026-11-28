import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { allauth, AllauthUser } from '../../api/allauth';
import AuthLayout from './AuthLayout';
import { LoginState } from './LoginPage';

export default function AccountPage() {
    const navigate = useNavigate();
    const [user, setUser] = useState<AllauthUser>();
    const [error, setError] = useState<string>();
    const [signingOut, setSigningOut] = useState(false);

    useEffect(() => {
        allauth.session().then(response => {
            if (response.status === 200 && response.data?.user) setUser(response.data.user);
            else navigate('/anmelden', { replace: true, state: { from: '/konto' } satisfies LoginState });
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

    if (!user) return null;
    return <AuthLayout eyebrow="DEIN KONTO" title={`Willkommen, ${user.display}.`} intro="Du bist angemeldet und deine E-Mail-Adresse ist bestätigt.">
        <p className="pp-notice" role="status">Als Nächstes kannst du hier deine Kinder anlegen und ein Schließfach buchen.</p>
        <button type="button" className="pp-secondary" onClick={signOut} disabled={signingOut}>{signingOut ? 'Wird abgemeldet …' : 'Abmelden'}</button>
        {error && <p role="alert" className="pp-notice pp-notice-error">{error}</p>}
    </AuthLayout>;
}
