import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ActiveHold, Compartment, getLockerMap, LockerMap, LockerMapResult, LockerUnit, MapRoom, releaseHold, reserveLocker } from '../../api/lockerMap';
import { Brand } from '../../components/ParentBrand';
import FloorPlan from '../../components/locker/FloorPlan';
import FloorSwitcher, { floorShortName } from '../../components/locker/FloorSwitcher';
import LockerFace, { compartmentLabel, unitLabel } from '../../components/locker/LockerFace';
import ReservationBar from '../../components/locker/ReservationBar';
import { PAYMENT_IN_PROGRESS } from './checkout';
import { LoginState } from './LoginPage';
import './Portal.css';
import '../../components/locker/LockerPicker.css';

// retry: the map could not be reloaded, so the notice offers to load it again.
type Notice = { tone: 'info' | 'error'; text: string; retry?: boolean };

const STALE_MAP = 'Die Verfügbarkeit der Fächer konnte nicht aktualisiert werden.';
type Located = { unit: LockerUnit; compartment: Compartment; label: string; place: string };

function locate(map: LockerMap, lockerId: string | undefined): Located | undefined {
    for (const unit of map.units) {
        const compartment = unit.compartments.find(c => c.id === lockerId);
        if (!compartment) continue;
        const floor = map.floors.find(f => f.id === unit.floor_id);
        const place = `Schrank ${unitLabel(unit.number)} · ${floor ? floorShortName(floor.level) : ''}`;
        return { unit, compartment, label: compartmentLabel(unit.number, compartment.compartment), place };
    }
    return undefined;
}

function withOwnHold(map: LockerMap, hold: ActiveHold): LockerMap {
    return {
        ...map,
        hold,
        units: map.units.map(unit => ({
            ...unit,
            compartments: unit.compartments.map(c => (c.id === hold.locker_id ? { ...c, status: 'held_by_pupil' } : c)),
        })),
    };
}

// The hold is gone (released or expired); its compartment counts as free until the next reload says otherwise.
function withoutOwnHold(map: LockerMap): LockerMap {
    return {
        ...map,
        hold: null,
        units: map.units.map(unit => ({
            ...unit,
            compartments: unit.compartments.map(c => (c.status === 'held_by_pupil' ? { ...c, status: 'free' } : c)),
        })),
    };
}

// Units the server did not rank (for example on another floor) go last.
function nearbyRank(room: MapRoom, unitId: string): number {
    const rank = room.nearby_unit_ids.indexOf(unitId);
    return rank < 0 ? Number.MAX_SAFE_INTEGER : rank;
}

const REFRESH_AFTER_MS = 10000;

export default function LockerPickerPage() {
    const { pupilId = '' } = useParams();
    const navigate = useNavigate();
    const [result, setResult] = useState<LockerMapResult>();
    const [floorId, setFloorId] = useState<string>();
    const [roomId, setRoomId] = useState<string>();
    const [selectedId, setSelectedId] = useState<string>();
    const [lostId, setLostId] = useState<string>();
    const [notice, setNotice] = useState<Notice>();
    const [busy, setBusy] = useState(false);
    const [highlightedUnit, setHighlightedUnit] = useState<number>();
    const [pendingUnit, setPendingUnit] = useState<number>();
    const lastLoad = useRef(0);
    const generation = useRef(0);
    const expiredHoldId = useRef<string>();
    const selection = useRef(selectedId);
    selection.current = selectedId;

    const refresh = useCallback(async (): Promise<LockerMapResult> => {
        lastLoad.current = Date.now();
        const ticket = ++generation.current;
        const next = await getLockerMap(pupilId);
        // An older snapshot answering late must not undo a newer one, such as the hold just reserved.
        if (ticket !== generation.current) return next;
        if (next.kind === 'signed-out') {
            navigate('/anmelden', { replace: true, state: { from: `/konto/schliessfach/${pupilId}` } satisfies LoginState });
            return next;
        }
        // A failed reload keeps the map on screen: hiding it would also hide an active hold and its controls.
        setResult(current => (next.kind === 'unavailable' && current?.kind === 'ok' ? current : next));
        if (next.kind === 'ok') {
            const chosen = selection.current && locate(next.map, selection.current);
            if (chosen && chosen.compartment.status !== 'free') {
                setSelectedId(undefined);
                setNotice({ tone: 'error', text: `Fach ${chosen.label} ist inzwischen nicht mehr frei. Bitte wähle ein anderes Fach.` });
            }
        }
        return next;
    }, [navigate, pupilId]);

    useEffect(() => { refresh(); }, [refresh]);

    // No websockets: refresh the snapshot when the guardian comes back to the tab.
    useEffect(() => {
        const comeBack = () => {
            if (document.visibilityState === 'visible' && Date.now() - lastLoad.current > REFRESH_AFTER_MS) refresh();
        };
        document.addEventListener('visibilitychange', comeBack);
        window.addEventListener('focus', comeBack);
        return () => {
            document.removeEventListener('visibilitychange', comeBack);
            window.removeEventListener('focus', comeBack);
        };
    }, [refresh]);

    useEffect(() => {
        if (pendingUnit === undefined) return;
        const element = document.getElementById(`lp-unit-${pendingUnit}`);
        if (!element) return;
        element.scrollIntoView({ behavior: 'smooth', block: 'center' });
        setHighlightedUnit(pendingUnit);
        setPendingUnit(undefined);
        window.setTimeout(() => setHighlightedUnit(current => (current === pendingUnit ? undefined : current)), 1600);
    }, [pendingUnit, floorId, result]);

    const map = result?.kind === 'ok' ? result.map : undefined;
    const classroom = map?.rooms.find(room => room.id === map.classroom_id);

    const focusRoom = useCallback((m: LockerMap, room: MapRoom) => {
        setFloorId(room.floor_id);
        setRoomId(room.id);
        setNotice(undefined);
        if (m.hold) return;

        const suggestion = room.suggestion;
        const nearby = suggestion && locate(m, suggestion.locker_id);
        if (!suggestion || !nearby || nearby.compartment.status !== 'free') {
            setSelectedId(undefined);
            setNotice({ tone: 'error', text: 'Auf keinem Stockwerk ist derzeit ein Fach verfügbar.' });
            return;
        }

        setSelectedId(nearby.compartment.id);
        setFloorId(nearby.unit.floor_id);
        if (suggestion.crossed_floor) {
            setRoomId(undefined);
            const target = m.floors.find(candidate => candidate.id === nearby.unit.floor_id);
            setNotice({
                tone: 'info',
                text: `Auf ${floorShortName(target?.level ?? 0)} ist das nächste freie Fach vorausgewählt, da auf diesem Stockwerk keines mehr verfügbar ist.`,
            });
        } else {
            setNotice({ tone: 'info', text: `Das nächstgelegene freie Fach ${nearby.label} ist vorausgewählt. Es wird erst reserviert, wenn du auf „Schließfach reservieren“ tippst.` });
        }
    }, []);

    useEffect(() => {
        if (!map || floorId) return;
        if (classroom) focusRoom(map, classroom);
        else setFloorId(map.floors[0]?.id);
    }, [map, floorId, classroom, focusRoom]);

    const freeByFloor = useMemo(() => {
        const counts: Record<string, number> = {};
        map?.units.forEach(unit => {
            counts[unit.floor_id] = (counts[unit.floor_id] ?? 0) + unit.compartments.filter(c => c.status === 'free').length;
        });
        return counts;
    }, [map]);

    if (!result) return <Shell><p className="lp-loading">Schließfächer werden geladen …</p></Shell>;
    if (result.kind !== 'ok') {
        const text = result.kind === 'closed'
            ? 'Für dieses Kind ist gerade keine Schließfachbuchung möglich – die Buchung ist geschlossen, die Klasse fehlt oder es ist schon ein Fach gebucht.'
            : result.kind === 'not-found' ? 'Dieses Kind wurde nicht gefunden.' : 'Die Schließfächer konnten nicht geladen werden. Bitte versuche es später erneut.';
        return <Shell><p role="alert" className="pp-notice pp-notice-error">{text}</p><Link className="pp-primary" to="/konto">Zur Übersicht</Link></Shell>;
    }

    const m = result.map;
    const floor = m.floors.find(f => f.id === floorId) ?? m.floors[0];
    const browsedRoom = m.rooms.find(room => room.id === roomId && room.floor_id === floor?.id);
    const units = m.units.filter(unit => unit.floor_id === floor?.id)
        .sort((a, b) => (browsedRoom ? nearbyRank(browsedRoom, a.id) - nearbyRank(browsedRoom, b.id) : 0) || a.number - b.number);
    const roomsOnFloor = m.rooms.filter(room => room.floor_id === floor?.id).sort((a, b) => a.label.localeCompare(b.label));
    const held = m.hold ? locate(m, m.hold.locker_id) : undefined;
    const selected = locate(m, selectedId);
    const price = (m.school_year.price_cents / 100).toLocaleString('de-DE', { style: 'currency', currency: m.school_year.currency });
    const nearestAvailableFloor = m.floors.filter(candidate => candidate.id !== floor?.id && freeByFloor[candidate.id] > 0)
        .sort((a, b) => Math.abs(a.level - (floor?.level ?? 0)) - Math.abs(b.level - (floor?.level ?? 0)))[0];

    function chooseFloor(id: string) {
        setFloorId(id);
        setRoomId(current => {
            const room = m.rooms.find(r => r.id === current);
            if (room?.floor_id === id) return current;
            return classroom?.floor_id === id ? classroom.id : undefined;
        });
    }

    function chooseRoom(id: string) {
        const room = m.rooms.find(r => r.id === id && r.floor_id === floor?.id);
        if (room) focusRoom(m, room);
    }

    function showUnit(number: number) {
        // Cabinet numbers are only unique per floor.
        const unit = units.find(candidate => candidate.number === number);
        const firstFree = unit?.compartments.find(c => c.status === 'free');
        const alreadyChosen = unit?.compartments.some(c => c.id === selectedId);
        if (unit && firstFree && !alreadyChosen && !m.hold && !busy) {
            setSelectedId(firstFree.id);
            setLostId(undefined);
            setNotice({ tone: 'info', text: `Fach ${compartmentLabel(unit.number, firstFree.compartment)} ist vorausgewählt. Du kannst im Schrank ein anderes freies Fach antippen.` });
        }
        const element = document.getElementById(`lp-unit-${number}`);
        if (!element) {
            setPendingUnit(number);
            return;
        }
        element.scrollIntoView({ behavior: 'smooth', block: 'center' });
        setHighlightedUnit(number);
        window.setTimeout(() => setHighlightedUnit(current => (current === number ? undefined : current)), 1600);
    }

    function select(compartment: Compartment) {
        setNotice(undefined);
        setLostId(undefined);
        setSelectedId(current => (current === compartment.id ? undefined : compartment.id));
    }

    async function reserve() {
        if (!selected) return;
        setBusy(true);
        setNotice(undefined);
        const outcome = await reserveLocker(m.pupil.id, selected.compartment.id);
        if (outcome.kind === 'ok') {
            setSelectedId(undefined);
            setResult(current => (current?.kind === 'ok' ? { kind: 'ok', map: withOwnHold(current.map, outcome.hold) } : current));
            const fresh = await refresh();
            const reserved = `Fach ${selected.label} ist jetzt für ${m.pupil.first_name} reserviert. Schließe die Bezahlung innerhalb von 15 Minuten ab.`;
            setNotice(fresh.kind === 'ok' ? { tone: 'info', text: reserved } : { tone: 'error', text: `${reserved} ${STALE_MAP}`, retry: true });
        } else if (outcome.kind === 'rejected') {
            setSelectedId(undefined);
            const fresh = await refresh();
            const now = fresh.kind === 'ok' ? locate(fresh.map, selected.compartment.id) : undefined;
            if (now?.compartment.status === 'taken') {
                setLostId(selected.compartment.id);
                setNotice({ tone: 'error', text: `Fach ${selected.label} wurde gerade von jemand anderem reserviert. Für dich wurde nichts reserviert und nichts berechnet – bitte wähle ein anderes Fach.` });
            } else if (now?.compartment.status === 'out_of_service') {
                setNotice({ tone: 'error', text: `Fach ${selected.label} ist gerade nicht verfügbar. Für dich wurde nichts reserviert und nichts berechnet – bitte wähle ein anderes Fach.` });
            } else {
                setNotice({ tone: 'error', text: `Fach ${selected.label} konnte nicht reserviert werden. Bitte lade die Seite neu und versuche es erneut.` });
            }
        } else if (outcome.kind === 'unavailable') {
            setNotice({ tone: 'error', text: 'Die Reservierung konnte nicht gesendet werden. Bitte prüfe deine Verbindung und versuche es erneut – dein Fach ist noch ausgewählt.' });
        } else {
            navigate('/anmelden', { replace: true, state: { from: `/konto/schliessfach/${pupilId}` } satisfies LoginState });
        }
        setBusy(false);
    }

    async function release() {
        if (!m.hold) return;
        setBusy(true);
        const outcome = await releaseHold(m.hold.id);
        if (outcome === 'released') dropOwnHold();
        const fresh = await refresh();
        setBusy(false);
        if (outcome === 'payment-in-progress') {
            setNotice({ tone: 'error', text: PAYMENT_IN_PROGRESS });
            return;
        }
        if (outcome === 'failed') {
            setNotice({ tone: 'error', text: 'Die Reservierung konnte nicht aufgehoben werden. Bitte versuche es erneut.' });
            return;
        }
        const text = 'Die Reservierung ist aufgehoben. Du kannst ein anderes Fach wählen.';
        setNotice(fresh.kind === 'ok' ? { tone: 'info', text } : { tone: 'error', text: `${text} ${STALE_MAP}`, retry: true });
    }

    async function expire() {
        // A device clock ahead of the server's expires the hold early; when the reload still returns it, wait for the server.
        if (!m.hold || m.hold.id === expiredHoldId.current) return;
        expiredHoldId.current = m.hold.id;
        dropOwnHold();
        const fresh = await refresh();
        const text = 'Deine Reservierung ist abgelaufen. Das Fach ist wieder für alle frei – wähle es erneut, falls es noch frei ist.';
        setNotice(fresh.kind === 'ok' ? { tone: 'error', text } : { tone: 'error', text: `${text} ${STALE_MAP}`, retry: true });
    }

    function dropOwnHold() {
        setResult(current => (current?.kind === 'ok' ? { kind: 'ok', map: withoutOwnHold(current.map) } : current));
    }

    async function reload() {
        setBusy(true);
        const fresh = await refresh();
        setBusy(false);
        if (fresh.kind === 'ok') setNotice(undefined);
    }

    return <Shell>
        <div className="lp-intro">
            <p className="pp-eyebrow">SCHLIESSFACH BUCHEN · SCHULJAHR {m.school_year.label}</p>
            <h1>Ein Fach für {m.pupil.first_name}</h1>
            <p>{classroom
                ? <>Dein Klassenraum ist <strong>{classroom.label}</strong> (Klasse {m.pupil.class_label}). Du kannst jedes Stockwerk ansehen.</>
                : <>Wähle ein Stockwerk und ein freies Fach.</>}</p>
        </div>
        {notice && <p role={notice.tone === 'error' ? 'alert' : 'status'} className={`pp-notice${notice.tone === 'error' ? ' pp-notice-error' : ''} lp-notice`}>
            {notice.text}
            {notice.retry && <> <button type="button" className="pp-text" onClick={reload} disabled={busy}>Neu laden</button></>}
        </p>}
        <div className="lp-layout">
            <section className="lp-map-column" aria-label="Lageplan">
                <FloorSwitcher floors={m.floors} selectedId={floor?.id ?? ''} classroomFloorId={classroom?.floor_id ?? ''}
                    freeByFloor={freeByFloor} onSelect={chooseFloor} />
                <div className="lp-map-card">
                    <div className="lp-map-toolbar">
                        <div className="lp-map-room-controls">
                            <label>Raum
                                <select value={roomId ?? ''} onChange={event => chooseRoom(event.target.value)}>
                                    <option value="" disabled>Raum wählen</option>
                                    {roomsOnFloor.map(room => <option key={room.id} value={room.id}>
                                        {room.label}{room.id === classroom?.id ? ` · Klassenraum ${m.pupil.class_label}` : ''}
                                    </option>)}
                                </select>
                            </label>
                            {classroom && roomId !== classroom.id && <button type="button" className="pp-text" onClick={() => focusRoom(m, classroom)}>Zum Klassenraum</button>}
                        </div>
                        {floor?.plan && <ul className="lp-plan-legend">
                            {classroom?.floor_id === floor.id && <li><span className="lp-swatch lp-swatch-classroom" />Klassenraum {m.pupil.class_label}</li>}
                            <li><span className="lp-swatch lp-swatch-free">5</span>Schrank, Zahl = freie Fächer</li>
                            <li><span className="lp-swatch lp-swatch-chosen">5</span>Schrank mit deinem Fach</li>
                            <li><span className="lp-swatch lp-swatch-full">0</span>kein Fach frei</li>
                        </ul>}
                    </div>
                    {floor && <FloorPlan key={floor.id} plan={floor.plan} title={floor.label} rooms={roomsOnFloor}
                        classroomId={classroom?.floor_id === floor.id ? classroom.id : undefined}
                        classLabel={m.pupil.class_label} browsedRoomId={browsedRoom?.id}
                        units={units.map(unit => ({
                            number: unit.number, x: unit.x, y: unit.y,
                            chosen: unit.compartments.some(c => c.id === selectedId),
                            free: unit.compartments.filter(c => c.status === 'free').length,
                            total: unit.compartments.length,
                        }))}
                        onUnit={showUnit} onRoom={chooseRoom} />}
                    {floor && <p className="lp-map-caption">{floor.label}</p>}
                </div>
            </section>
            <section className="lp-faces-column" aria-label="Schließfächer">
                <div className="lp-faces-toolbar">
                    {held && <p className="lp-hold-hint">Solange Fach {held.label} reserviert ist, kannst du kein anderes wählen. Hebe die Reservierung auf, um zu wechseln.</p>}
                    <ul className="lp-legend">
                        <li><span className="lp-key lp-door-free" />frei</li>
                        <li><span className="lp-key lp-door-selected" />gewählt</li>
                        <li><span className="lp-key lp-door-taken" />belegt</li>
                        <li><span className="lp-key lp-door-out_of_service" />nicht verfügbar</li>
                    </ul>
                </div>
                {units.map(unit => <LockerFace key={unit.id} unit={unit} floorName={floor ? floorShortName(floor.level) : ''}
                    selectedId={selectedId} lostId={lostId} locked={Boolean(m.hold) || busy}
                    highlighted={unit.number === highlightedUnit} onSelect={select} />)}
                {!units.length && <div className="lp-empty">
                    <p>Auf diesem Stockwerk gibt es keine Schließfächer.</p>
                    {nearestAvailableFloor && <button type="button" className="pp-text" onClick={() => chooseFloor(nearestAvailableFloor.id)}>
                        {floorShortName(nearestAvailableFloor.level)} ansehen ({freeByFloor[nearestAvailableFloor.id]} frei)
                    </button>}
                </div>}
            </section>
        </div>
        <ReservationBar childName={m.pupil.first_name} price={price}
            selection={selected && { label: selected.label, place: selected.place }}
            hold={m.hold && held ? { ...m.hold, label: held.label, place: held.place } : undefined}
            busy={busy} onReserve={reserve} onRelease={release}
            onPay={() => navigate(`/konto/schliessfach/${pupilId}/zusammenfassung`)}
            onRefresh={reload} onExpired={expire} />
    </Shell>;
}

function Shell({ children }: { children: React.ReactNode }) {
    return <div className="pp-root lp-root">
        <header className="pp-header">
            <Brand />
            <Link to="/konto" className="lp-back">← Zur Übersicht</Link>
        </header>
        <main className="lp-main">{children}</main>
    </div>;
}
