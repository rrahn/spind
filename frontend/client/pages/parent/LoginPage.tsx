import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { allauth, isPending } from '../../api/allauth';
import AuthLayout from './AuthLayout';
import PasswordField from './PasswordField';

export type LoginState = { from?: string; notice?: string } | null;

export default function LoginPage() {
    const navigate = useNavigate();
    const state = useLocation().state as LoginState;
    const destination = state?.from ?? '/konto';
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState<string>();
    const [submitting, setSubmitting] = useState(false);

    useEffect(() => {
        allauth.session().then(response => {
            if (response.status === 200) navigate(destination, { replace: true });
        });
    }, [navigate, destination]);

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        setSubmitting(true);
        setError(undefined);
        const response = await allauth.login(email.trim(), password);
        setSubmitting(false);
        if (response.status === 200) {
            navigate(destination, { replace: true });
        } else if (isPending(response, 'verify_email')) {
            navigate('/registrieren/bestaetigen', { state: { email: email.trim() } });
        } else if (response.status === 429) {
            setError('Zu viele Versuche. Bitte warte einen Moment.');
        } else {
            setError(response.errors?.[0]?.message ?? 'Die Anmeldung ist fehlgeschlagen. Bitte versuche es erneut.');
        }
    }

    return <AuthLayout eyebrow="ELTERNPORTAL" title="Willkommen zurück." intro="Melde dich mit deiner E-Mail-Adresse und deinem Passwort an.">
        <form onSubmit={submit}>
            {state?.notice && <p role="status" className="pp-notice">{state.notice}</p>}
            <label>E-Mail-Adresse<input name="email" type="email" autoComplete="username" required placeholder="name@beispiel.de" value={email} onChange={event => setEmail(event.target.value)} aria-invalid={!!error} aria-describedby={error ? 'login-error' : undefined} /></label>
            <PasswordField id="login-password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} invalid={!!error} describedBy={error ? 'login-error' : undefined} />
            <button className="pp-primary" type="submit" disabled={submitting}>{submitting ? 'Wird geprüft …' : 'Anmelden'} <span aria-hidden="true">→</span></button>
            {error && <p id="login-error" role="alert" className="pp-notice pp-notice-error">{error}</p>}
            <p className="pp-form-note">Noch kein Konto? <Link className="pp-text" to="/registrieren">Registrieren</Link></p>
        </form>
    </AuthLayout>;
}
