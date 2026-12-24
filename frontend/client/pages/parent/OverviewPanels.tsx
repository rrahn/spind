import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Child, Overview, OverviewBooking } from '../../api/portal';
import AccessCodeDialog from './AccessCodeDialog';
import AddChildDialog from './AddChildDialog';

const date = (iso: string) => new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });

type EditChild = (child: Child) => void;

function Field({ caption, children }: { caption: string; children: React.ReactNode }) {
    return <div><dt>{caption}</dt><dd>{children}</dd></div>;
}

export function ChildrenList({ items, onChildAdded, onEditChild }: { items: Child[]; onChildAdded: () => void; onEditChild: EditChild }) {
    return <aside className="pp-management-sidebar" aria-labelledby="pp-children-heading">
        <div className="pp-section-heading"><h2 id="pp-children-heading">Meine Kinder</h2><span className="pp-count">{items.length}</span></div>
        {items.length ? <div className="pp-profile-list">{items.map(child => <article key={child.id} className="pp-profile">
            <div className="pp-profile-heading"><div>
                <h3>{child.first_name} {child.last_name}</h3>
                {child.class_label
                    ? <p className="pp-profile-meta">Klasse {child.class_label} · Raum {child.classroom}</p>
                    : <p className="pp-profile-meta pp-profile-meta-missing"><span aria-hidden="true">⚠</span> Noch keiner Klasse zugeordnet</p>}
                <button type="button" className="pp-text" onClick={() => onEditChild(child)}>Bearbeiten</button>
            </div></div>
        </article>)}</div> : <p className="pp-profile-empty">Noch keine Kinder registriert. Lege zuerst ein Kinderprofil an, danach kannst du ein Schließfach buchen.</p>}
        <AddChildDialog onAdded={onChildAdded} />
    </aside>;
}

const HISTORY_STATUS: Record<OverviewBooking['status'], string> = {
    confirmed: 'Gebucht',
    cancelled: 'Gekündigt',
    revoked: 'Entzogen',
    ended: 'Beendet',
};

function LockerCode({ status, onReveal }: { status: OverviewBooking['code_status']; onReveal: () => void }) {
    if (status === 'ready') return <button type="button" onClick={onReveal}>Code anzeigen</button>;
    if (status === 'pending') return <span className="pp-locker-code-status">Code wird erstellt</span>;
    return <span className="pp-locker-code-status">Code nicht verfügbar</span>;
}

function CurrentBooking({ booking }: { booking: OverviewBooking }) {
    const [revealing, setRevealing] = React.useState(false);
    return <article className="pp-dash-booking">
        <div className="pp-small-locker">
            <span className="pp-locker-vents" aria-hidden="true" />
            <div className="pp-locker-center"><strong>{booking.locker}</strong><LockerCode status={booking.code_status} onReveal={() => setRevealing(true)} /></div>
            <span className="pp-locker-handle" aria-hidden="true" />
        </div>
        <div className="pp-dash-booking-info">
            <header className="pp-dash-booking-head">
                <h2 className="pp-booking-child-name">{booking.child_name}</h2>
                <span className="pp-tag pp-tag-ready">Gebucht am <time dateTime={booking.booked_at}>{date(booking.booked_at)}</time></span>
            </header>
            <dl className="pp-dash-booking-meta">
                <Field caption="Buchungszeitraum">Schuljahr {booking.school_year}</Field>
                <Field caption="Klasse">{booking.class_label}</Field>
                <Field caption="Ort">{booking.location}</Field>
            </dl>
            {booking.code_status !== 'ready' && booking.code_status !== 'pending' && <p className="pp-locker-code-help">
                Der Code für dieses Schließfach ist gerade nicht verfügbar. Bitte kontaktiere die Schule.
            </p>}
        </div>
        {revealing && <AccessCodeDialog bookingId={booking.id} locker={booking.locker} onClose={() => setRevealing(false)} />}
    </article>;
}

function Availability({ overview, onEditChild }: { overview: Overview; onEditChild: EditChild }) {
    const { release, children, current_bookings: bookings } = overview;
    const bookable = children.filter(child => child.can_book);
    if (!release.open) return <section className="pp-compact-availability">
        <h2>Buchung derzeit geschlossen</h2>
        <p>Die Verwaltung hat noch kein neues Schuljahr zur Buchung freigegeben. Bestehende Buchungen bleiben sichtbar.</p>
    </section>;
    const booked = new Set(bookings.filter(booking => booking.school_year === release.school_year).map(booking => booking.pupil_id));
    const needClass = children.filter(child => !child.class_id && !booked.has(child.id));
    if (!bookable.length && !needClass.length) return <section className="pp-compact-availability">
        <h2>Schließfach buchen · Schuljahr {release.school_year}</h2>
        <p>{children.length ? `Für das Schuljahr ${release.school_year} ist kein weiteres Kind buchbar.` : 'Registriere zuerst ein Kind in der Kinderverwaltung.'}</p>
    </section>;
    return <>
        {bookable.map(child => <BookingOffer key={child.id} child={child} schoolYear={release.school_year} />)}
        {needClass.map(child => <BookingOffer key={child.id} child={child} schoolYear={release.school_year} onEditChild={onEditChild} />)}
    </>;
}

/** Without `onEditChild` the child can book; with it, booking is blocked until a class is chosen. */
function BookingOffer({ child, schoolYear, onEditChild }: { child: Child; schoolYear: string | null; onEditChild?: EditChild }) {
    const navigate = useNavigate();
    const [message, setMessage] = React.useState(false);
    const [tipDismissed, setTipDismissed] = React.useState(false);
    const hintId = React.useId();
    const name = `${child.first_name} ${child.last_name}`;
    const blocked = Boolean(onEditChild);
    const hint = `Bitte wähle zuerst eine Klasse für ${name} aus.`;
    React.useEffect(() => {
        if (!blocked) return undefined;
        const dismiss = (event: KeyboardEvent) => { if (event.key === 'Escape') setTipDismissed(true); };
        document.addEventListener('keydown', dismiss);
        return () => document.removeEventListener('keydown', dismiss);
    }, [blocked]);
    return <section className="pp-compact-availability">
        <h2>Schließfach buchen</h2>
        <div className="pp-booking-offer">
            <dl className="pp-booking-meta">
                <Field caption="Kind">{name}</Field>
                <Field caption="Buchungszeitraum">Schuljahr {schoolYear}</Field>
            </dl>
            <span className={tipDismissed ? 'pp-book-action pp-tooltip-dismissed' : 'pp-book-action'}
                onMouseEnter={() => setTipDismissed(false)} onFocus={() => setTipDismissed(false)}>
                <button type="button" className="pp-primary" aria-disabled={blocked || undefined}
                    aria-describedby={blocked ? hintId : undefined} onClick={() => (blocked ? setMessage(true) : navigate(`/konto/schliessfach/${child.id}`))}>Schließfach buchen</button>
                {blocked && <span id={hintId} role="tooltip" className="pp-tooltip">{hint}</span>}
            </span>
        </div>
        {message && blocked && <p role="alert" className="pp-notice pp-notice-warning">{hint}{' '}
            <button type="button" className="pp-text" onClick={() => onEditChild?.(child)}>Klasse auswählen</button></p>}
    </section>;
}

export function BookingsPanel({ overview, onEditChild }: { overview: Overview; onEditChild: EditChild }) {
    const { current_bookings: current, past_bookings: past } = overview;
    return <section className="pp-booking-panel pp-compact-panel" aria-labelledby="pp-bookings-heading">
        <div className="pp-section-heading"><h1 id="pp-bookings-heading">Meine Schließfächer</h1><span className="pp-count">{current.length} gebucht</span></div>
        <div className="pp-locker-bookings">{current.map(booking => <CurrentBooking key={booking.id} booking={booking} />)}</div>
        {!current.length && <p className="pp-compact-empty">Keine laufende Buchung.</p>}
        <Availability overview={overview} onEditChild={onEditChild} />
        <section className="pp-compact-history"><h2>Ältere Buchungen</h2>
            {past.length ? <div className="pp-history-scroll" tabIndex={0} role="region" aria-label="Ältere Buchungen – scrollbare Liste">
                {past.map(booking => <article key={booking.id}><div><strong>{booking.locker}</strong><span>{booking.child_name}</span><span>Schuljahr {booking.school_year}</span></div><span className="pp-tag">{HISTORY_STATUS[booking.status]}</span></article>)}
            </div> : <p className="pp-history-empty">Noch keine älteren Buchungen.</p>}
        </section>
    </section>;
}
