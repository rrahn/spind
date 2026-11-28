import React, { useState } from 'react';

type Props = {
    id: string;
    autoComplete: 'new-password' | 'current-password';
    value: string;
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => void;
    minLength?: number;
    invalid?: boolean;
    describedBy?: string;
};

export default function PasswordField({ id, autoComplete, value, onChange, minLength, invalid, describedBy }: Props) {
    const [visible, setVisible] = useState(false);
    const label = visible ? 'Passwort verbergen' : 'Passwort anzeigen';
    return <>
        <label className="pp-password-label" htmlFor={id}>Passwort</label>
        <div className="pp-password-field">
            <input id={id} name="password" type={visible ? 'text' : 'password'} autoComplete={autoComplete} required minLength={minLength} value={value} onChange={onChange} aria-invalid={invalid} aria-describedby={describedBy} />
            <button type="button" className="pp-password-toggle" onClick={() => setVisible(current => !current)} aria-label={label} title={label}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    {visible
                        ? <path d="M3 10c2.3 2.7 5.3 4 9 4s6.7-1.3 9-4M5 12l-1.5 2M9 13.5l-.5 2.5M15 13.5l.5 2.5M19 12l1.5 2" />
                        : <><path d="M2.5 12C4.8 8.2 8 6 12 6s7.2 2.2 9.5 6c-2.3 3.8-5.5 6-9.5 6s-7.2-2.2-9.5-6Z" /><circle cx="12" cy="12" r="2.7" /></>}
                </svg>
            </button>
        </div>
    </>;
}
