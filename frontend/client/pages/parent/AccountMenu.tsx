import React, { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';

type Props = { firstName: string; fullName: string; email: string; signingOut: boolean; onSignOut: () => void };

function Chevron() {
    return <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg>;
}

export default function AccountMenu({ firstName, fullName, email, signingOut, onSignOut }: Props) {
    const menu = useRef<HTMLDetailsElement>(null);

    useEffect(() => {
        function dismiss(event: PointerEvent) {
            if (event.target instanceof Node && !menu.current?.contains(event.target)) menu.current?.removeAttribute('open');
        }
        document.addEventListener('pointerdown', dismiss);
        return () => document.removeEventListener('pointerdown', dismiss);
    }, []);

    return <details ref={menu} className="pp-account-menu" onKeyDown={event => {
        if (event.key === 'Escape') {
            event.preventDefault();
            menu.current?.removeAttribute('open');
            menu.current?.querySelector('summary')?.focus();
        }
    }}>
        <summary aria-label={`Kontomenü für ${fullName}`}>
            <span className="pp-avatar" aria-hidden="true">{(firstName || email)[0].toUpperCase()}</span>
            <span className="pp-account-name">{firstName || email}</span>
            <Chevron />
        </summary>
        <div className="pp-account-dropdown">
            <div className="pp-account-identity"><strong>{fullName}</strong><span>{email}</span></div>
            <div className="pp-account-links">
                <Link to="/konto" aria-current="page" onClick={() => menu.current?.removeAttribute('open')}>Übersicht</Link>
            </div>
            <button type="button" className="pp-account-signout" onClick={onSignOut} disabled={signingOut}>{signingOut ? 'Wird abgemeldet …' : 'Abmelden'}</button>
        </div>
    </details>;
}
