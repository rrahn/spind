import { expect, test, type Page } from '@playwright/test';
import { demoLockerMap, withHold, withSuggestion, withTaken } from '../client/api/lockerMap.fixture.ts';
import type { LockerMap } from '../client/api/lockerMap.ts';

test.use({ baseURL: `http://127.0.0.1:${process.env.APP_PORT ?? '3100'}` });

async function serveMap(page: Page, current: () => LockerMap) {
    await page.route('**/api/v1/pupils/p1/locker-map', route => route.fulfill({ json: current() }));
}

function withoutFreeLockers(map: LockerMap, floorId: string): LockerMap {
    return {
        ...map,
        units: map.units.map(unit => unit.floor_id === floorId ? {
            ...unit,
            compartments: unit.compartments.map(compartment => (
                compartment.status === 'free' ? { ...compartment, status: 'taken' as const } : compartment
            )),
        } : unit),
    };
}

test.describe('guardian picks a locker', () => {
    test('opens on the classroom floor and shows free-compartment counts for all 10 cabinets', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        await expect(page.getByRole('button', { name: /^EG/ })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Raum 007, Klassenraum 6A, ausgewählt' })).toBeVisible();
        await expect(page.getByRole('heading', { name: 'Schrank 001', exact: true })).toBeVisible();
        await expect(page.getByRole('heading', { name: 'Schrank 010', exact: true })).toBeVisible();
        await expect(page.locator('.lp-unit-marker')).toHaveCount(10);
        await expect(page.getByRole('button', { name: 'Schrank 001, 9 von 12 Fächern frei, enthält dein gewähltes Fach' })).toHaveText('9');
        const full = page.getByRole('button', { name: 'Schrank 010, 0 von 12 Fächern frei' });
        await expect(full).toHaveText('0');
        await expect(full).toHaveCSS('text-decoration-line', 'line-through');
        await expect(page.getByRole('button', { name: 'Fach 003-04, nicht verfügbar' })).toBeDisabled();
        await expect(page.getByText('nicht verfügbar', { exact: true }).first()).toBeVisible();
    });

    test('shares the room selector row when there is space and keeps both legends right-aligned', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        for (const { width, floor, sharesRow } of [
            { width: 390, floor: /^EG/, sharesRow: false },
            { width: 1280, floor: /^EG/, sharesRow: true },
            { width: 1280, floor: /^3\. OG/, sharesRow: true },
        ]) {
            await page.setViewportSize({ width, height: 800 });
            await page.getByRole('button', { name: floor }).click();
            await expect(page.locator('.lp-plan-artwork')).toBeVisible();

            for (const [legend, content, first] of [
                ['.lp-plan-legend', '.lp-plan-scroll', '.lp-plan'],
                ['.lp-legend', '.lp-faces-column', '.lp-face-card'],
            ]) {
                const lastItem = await page.locator(`${legend} li`).last().boundingBox();
                const contentBounds = await page.locator(content).boundingBox();
                const firstItem = await page.locator(first).first().boundingBox();
                if (!lastItem || !contentBounds || !firstItem) throw new Error(`Missing layout for ${legend}`);

                expect(lastItem.y + lastItem.height).toBeLessThanOrEqual(firstItem.y);
                expect(lastItem.x + lastItem.width).toBeCloseTo(contentBounds.x + contentBounds.width, 0);
            }

            const room = await page.getByRole('combobox', { name: 'Raum' }).boundingBox();
            const mapLegend = await page.locator('.lp-plan-legend').boundingBox();
            if (!room || !mapLegend) throw new Error('Missing map toolbar layout');

            if (sharesRow) {
                expect(mapLegend.x).toBeGreaterThanOrEqual(room.x + room.width);
                expect(mapLegend.y + mapLegend.height / 2).toBeCloseTo(room.y + room.height / 2, 0);
            } else {
                expect(mapLegend.y).toBeGreaterThanOrEqual(room.y + room.height);
            }
        }
    });

    test('keeps the room selector and lockers available without a working floor plan', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.route('**/assets/plans/hwg-floor-plan-eg.png', route => route.abort());
        await page.goto('/konto/schliessfach/p1');

        await expect(page.getByText(/gibt es noch keinen Lageplan/)).toBeVisible();
        await expect(page.locator('.lp-plan-legend')).toBeHidden();
        await expect(page.getByRole('combobox', { name: 'Raum' })).toBeEnabled();
        await expect(page.getByRole('heading', { name: 'Schrank 001', exact: true })).toBeVisible();
    });

    test('keeps map markers distinct in a narrow viewport', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');
        await page.setViewportSize({ width: 390, height: 800 });
        await expect(page.getByText('Für weitere Schränke den Plan seitlich verschieben.')).toBeVisible();
        await expect(page.locator('.lp-unit-marker')).toHaveCount(10);

        const overlaps = await page.locator('.lp-plan-annotations button').evaluateAll(markers => {
            const boxes = markers.map(marker => marker.getBoundingClientRect());
            const pairs: string[] = [];
            for (let i = 0; i < boxes.length; i++) {
                for (let j = i + 1; j < boxes.length; j++) {
                    const a = boxes[i];
                    const b = boxes[j];
                    if (a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top) {
                        pairs.push(`${markers[i].textContent}-${markers[j].textContent}`);
                    }
                }
            }
            return pairs;
        });

        expect(overlaps).toEqual([]);
        const rightmostCabinet = page.getByRole('button', { name: /^Schrank 008,/ });
        const bounds = await rightmostCabinet.boundingBox();
        expect(bounds?.width).toBeGreaterThanOrEqual(24);
        expect(bounds?.height).toBeGreaterThanOrEqual(24);
        await rightmostCabinet.click();
        await expect(page.getByRole('heading', { name: 'Schrank 008', exact: true })).toBeInViewport();
    });

    test('limits room choices to the selected floor and automatically selects the nearest available locker', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        await expect(page.locator('option[value="r103"]')).toHaveCount(0);
        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await expect(page.locator('option[value="r007"]')).toHaveCount(0);
        await page.locator('.lp-map-toolbar select').selectOption('r103');

        await expect(page.getByRole('button', { name: 'Fach 101-07, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeEnabled();
        await expect(page.getByRole('button', { name: /^1\. OG/ })).toHaveAttribute('aria-pressed', 'true');
        await page.getByRole('button', { name: 'Zum Klassenraum' }).click();
        await expect(page.getByRole('button', { name: /^EG/ })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Fach 001-03, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
    });

    test('keeps cabinets in number order when choosing a different room', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        const cabinets = page.locator('.lp-face-card h3');
        const numbers = Array.from({ length: 10 }, (_, i) => `Schrank ${String(i + 1).padStart(3, '0')}`);
        await expect(cabinets).toHaveText(numbers);

        await page.getByRole('button', { name: 'Raum 045', exact: true }).click();
        await expect(page.getByRole('button', { name: 'Fach 005-01, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(cabinets).toHaveText(numbers);

        await page.getByRole('combobox', { name: 'Raum' }).selectOption('r052');
        await expect(page.getByRole('button', { name: 'Fach 008-01, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(cabinets).toHaveText(numbers);
    });

    test('clicking the classroom selects the closest free compartment, marks its cabinet and stays in place', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');
        await page.setViewportSize({ width: 390, height: 800 });
        const classroom = page.getByRole('button', { name: 'Raum 007, Klassenraum 6A, ausgewählt' });
        await page.getByRole('button', { name: 'Fach 001-03, ausgewählt' }).click();
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeDisabled();
        await classroom.scrollIntoViewIfNeeded();
        const before = await page.evaluate(() => window.scrollY);

        await classroom.click();

        await expect(page.getByRole('button', { name: 'Fach 001-03, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Schrank 001, 9 von 12 Fächern frei, enthält dein gewähltes Fach' })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeEnabled();
        await expect(page.locator('body')).not.toContainText('ist jetzt für Jonas reserviert');
        await page.waitForTimeout(400);
        expect(await page.evaluate(() => window.scrollY)).toBe(before);
    });

    test('clicking a cabinet on the map jumps to it and preselects a free compartment', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        await page.getByRole('button', { name: /^Schrank 005,/ }).click();

        await expect(page.getByRole('heading', { name: 'Schrank 005', exact: true })).toBeInViewport();
        await expect(page.getByRole('button', { name: 'Fach 005-01, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: /^Schrank 005, .*enthält dein gewähltes Fach$/ })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeEnabled();
    });

    test('labels only real EG classrooms, including the one below the plan edge', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');

        await expect(page.getByRole('button', { name: /^Raum 018/ })).toHaveCount(0);
        const below = await page.getByRole('button', { name: 'Raum 003' }).boundingBox();
        const plan = await page.locator('.lp-plan').boundingBox();
        expect(below && plan && below.y + below.height <= plan.y + plan.height).toBe(true);
    });

    test('draws room boxes flat: 8% of the plan wide, 4% high, with the caption fitting inside', async ({ page }) => {
        await serveMap(page, demoLockerMap);
        await page.goto('/konto/schliessfach/p1');
        await page.setViewportSize({ width: 1280, height: 800 });

        const room = page.getByRole('button', { name: /^Raum 007/ });
        const box = await room.boundingBox();
        const plan = await page.locator('.lp-plan-annotations').boundingBox();
        expect(box && plan).toBeTruthy();
        expect(box!.width).toBeCloseTo(plan!.width * .08, 0);
        expect(box!.height).toBeCloseTo(plan!.width * .04, 0);
        await expect(room.locator('.lp-room-marker-prefix')).toBeVisible();
        expect(await room.evaluate(el => el.scrollHeight <= el.clientHeight)).toBe(true);
    });

    test('moves to the nearest available floor when the classroom floor is full', async ({ page }) => {
        const map = withSuggestion(withoutFreeLockers(demoLockerMap(), 'f0'), 'r007', 'u101', 'l101-7', true);
        await serveMap(page, () => map);
        await page.goto('/konto/schliessfach/p1');

        await expect(page.getByRole('button', { name: /^1\. OG/ })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Fach 101-07, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeEnabled();
        await expect(page.getByRole('status')).toContainText('Auf 1. OG ist das nächste freie Fach vorausgewählt');
    });

    test('only reserves after the explicit reserve action and then offers payment', async ({ page }) => {
        let map = demoLockerMap();
        const holds: unknown[] = [];
        await page.route('**/api/v1/overview', route => route.fulfill({ json: {
            guardian: { first_name: 'Ada', last_name: 'Beispiel', email: 'ada@example.invalid' },
            children: [{
                id: 'p1', first_name: 'Jonas', last_name: 'Beispiel', class_id: 'c1',
                class_label: '6A', classroom: '007', can_book: true,
            }],
            current_bookings: [], past_bookings: [], release: { open: true, school_year: '2027/28' },
        } }));
        await serveMap(page, () => map);
        await page.route('**/api/v1/holds', async route => {
            holds.push(route.request().postDataJSON());
            const expires = new Date(Date.now() + 30 * 60000).toISOString();
            map = withHold(map, 'l1-3', expires);
            await route.fulfill({ json: { id: 'h1', locker_id: 'l1-3', expires_at: expires } });
        });
        await page.goto('/konto');

        await page.getByRole('button', { name: 'Schließfach buchen' }).click();
        await expect(page.getByRole('button', { name: 'Fach 001-03, ausgewählt' })).toHaveAttribute('aria-pressed', 'true');
        expect(holds).toEqual([]);

        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();
        await expect.poll(() => holds).toEqual([{ pupil_id: 'p1', locker_id: 'l1-3' }]);
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();

        const hint = page.getByText(/^Solange Fach 001-03 reserviert ist/);
        const lockers = page.getByRole('region', { name: 'Schließfächer' });
        const legend = lockers.locator('.lp-legend');
        await expect(hint).toBeVisible();

        for (const width of [1280, 390]) {
            await page.setViewportSize({ width, height: 800 });
            const hintBounds = await hint.boundingBox();
            const legendBounds = await legend.boundingBox();
            const lockerBounds = await lockers.boundingBox();
            if (!hintBounds || !legendBounds || !lockerBounds) throw new Error('Missing locker toolbar layout');

            expect(legendBounds.x + legendBounds.width).toBeCloseTo(lockerBounds.x + lockerBounds.width, 0);
            if (width === 1280) {
                expect(hintBounds.x + hintBounds.width).toBeLessThanOrEqual(legendBounds.x);
                expect(hintBounds.y + hintBounds.height / 2).toBeCloseTo(legendBounds.y + legendBounds.height / 2, 0);
            } else {
                expect(hintBounds.y + hintBounds.height).toBeLessThanOrEqual(legendBounds.y);
            }
        }
    });

    test('reviews an active reservation and returns to the picker without losing it', async ({ page }) => {
        let map = demoLockerMap();
        await serveMap(page, () => map);
        await page.route('**/api/v1/holds', async route => {
            const expires = new Date(Date.now() + 30 * 60000).toISOString();
            map = withHold(map, 'l101-7', expires);
            await route.fulfill({ json: { id: 'h1', locker_id: 'l101-7', expires_at: expires } });
        });
        await page.goto('/konto/schliessfach/p1');

        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await page.getByRole('button', { name: 'Fach 101-07, frei' }).click();
        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();
        await page.getByRole('button', { name: 'Weiter zur Bezahlung' }).click();

        await expect(page).toHaveURL('/konto/schliessfach/p1/zusammenfassung');
        await expect(page.getByRole('heading', { name: 'Reservierungsübersicht' })).toBeVisible();
        await expect(page.getByText('Jonas', { exact: true })).toBeVisible();
        await expect(page.getByText('101-07', { exact: true })).toBeVisible();
        await expect(page.getByText('1. Obergeschoss', { exact: true })).toBeVisible();
        await expect(page.getByText('Schuljahr 2027/28', { exact: true })).toBeVisible();
        await expect(page.getByText(/20,00/)).toBeVisible();
        await expect(page.getByRole('button', { name: 'Bezahlen' })).toBeEnabled();

        await page.getByRole('link', { name: 'Zurück zur Fächerauswahl' }).click();

        await expect(page).toHaveURL('/konto/schliessfach/p1');
        await expect(page.getByRole('button', { name: 'Reservierung aufheben' })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();
        await expect(page.getByRole('button', { name: /^Fach .* ausgewählt$/ })).toHaveCount(0);
    });

    test('starts the checkout from the summary and follows the link to the hosted checkout', async ({ page }) => {
        const map = withHold(demoLockerMap(), 'l101-7', new Date(Date.now() + 30 * 60000).toISOString());
        await serveMap(page, () => map);
        const checkouts: string[] = [];
        await page.route('**/api/v1/holds/h1/checkout', async route => {
            checkouts.push(route.request().method());
            await route.fulfill({ json: { id: 'a1', status: 'pending', checkout_url: 'https://checkout.sumup.com/pay/a1', expires_at: map.hold?.expires_at } });
        });
        await page.route('**/api/v1/overview', route => route.fulfill({ json: {
            guardian: { first_name: 'Ada', last_name: 'Beispiel', email: 'ada@example.invalid' },
            children: [], current_bookings: [], past_bookings: [], release: { open: true, school_year: '2027/28' },
        } }));
        await page.route('https://checkout.sumup.com/pay/a1', route => route.fulfill({
            contentType: 'text/html', body: '<h1>SumUp Checkout</h1>',
        }));
        await page.goto('/konto/schliessfach/p1/zusammenfassung');

        await page.getByRole('button', { name: 'Bezahlen' }).click();

        await expect(page).toHaveURL('https://checkout.sumup.com/pay/a1');
        await expect(page.getByRole('heading', { name: 'SumUp Checkout' })).toBeVisible();
        expect(checkouts).toEqual(['POST']);
    });

    test('sends the guardian to the overview when booking is unavailable', async ({ page }) => {
        await page.route('**/api/v1/pupils/p1/locker-map', route => route.fulfill({
            status: 409, json: { detail: 'Booking is closed for this school year.' },
        }));
        await page.goto('/konto/schliessfach/p1/zusammenfassung');

        await expect(page.getByRole('alert')).toHaveText('Für dieses Kind ist derzeit keine Schließfachbuchung möglich.');
        await expect(page.getByRole('main').getByRole('link', { name: 'Zur Übersicht' })).toHaveAttribute('href', '/konto');
    });

    test('stops showing an active reservation summary when the hold expires', async ({ page }) => {
        await page.clock.install();
        const expires = new Date(Date.now() + 60000).toISOString();
        let map = withHold(demoLockerMap(), 'l101-7', expires);
        await serveMap(page, () => map);
        await page.goto('/konto/schliessfach/p1/zusammenfassung');
        await expect(page.getByRole('heading', { name: 'Reservierungsübersicht' })).toBeVisible();

        map = demoLockerMap();
        await page.clock.fastForward(75000);

        await expect(page.getByRole('alert')).toContainText('Es gibt keine aktive Reservierung');
        await expect(page.getByRole('heading', { name: 'Reservierungsübersicht' })).toBeHidden();
    });

    test('checks for a released hold when the guardian returns to the summary tab', async ({ page }) => {
        const expires = new Date(Date.now() + 30 * 60000).toISOString();
        let map = withHold(demoLockerMap(), 'l101-7', expires);
        await serveMap(page, () => map);
        await page.goto('/konto/schliessfach/p1/zusammenfassung');
        await expect(page.getByRole('heading', { name: 'Reservierungsübersicht' })).toBeVisible();

        map = demoLockerMap();
        await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));

        await expect(page.getByRole('alert')).toContainText('Es gibt keine aktive Reservierung');
    });

    test('waits for SumUp instead of offering release or running out while a payment is pending', async ({ page }) => {
        await page.clock.install();
        const map = withHold(demoLockerMap(), 'l101-7', new Date(Date.now() + 5 * 60000).toISOString(), true);
        let booked = false;
        await page.route('**/api/v1/pupils/p1/locker-map', route => (booked
            ? route.fulfill({ status: 409, json: { detail: 'This pupil already has a booking for the released school year.' } })
            : route.fulfill({ json: map })));
        await page.goto('/konto/schliessfach/p1');

        await expect(page.getByText(/Zahlung für Jonas läuft/)).toBeVisible();
        await expect(page.getByRole('button', { name: 'Reservierung aufheben' })).toHaveCount(0);
        await expect(page.getByRole('button', { name: 'Zur Bezahlung' })).toBeVisible();
        await page.clock.fastForward(6 * 60000);
        await expect(page.getByRole('alert')).toHaveCount(0);
        await expect(page.getByText(/Zahlung für Jonas läuft/)).toBeVisible();
        // SumUp takes no payment after the deadline; the checkout would only be refused.
        await expect(page.getByRole('button', { name: 'Zur Bezahlung' })).toHaveCount(0);

        booked = true;
        await page.getByRole('button', { name: 'Status aktualisieren' }).click();
        await expect(page.getByRole('alert')).toContainText('es ist schon ein Fach gebucht');
        await expect(page.getByRole('main').getByRole('link', { name: 'Zur Übersicht' })).toBeVisible();
    });

    test('tells the guardian when someone else reserved the locker first and keeps them on the floor', async ({ page }) => {
        let map = demoLockerMap();
        await serveMap(page, () => map);
        await page.route('**/api/v1/holds', async route => {
            map = withTaken(map, 'l101-7');
            await route.fulfill({ status: 409, json: { detail: 'This locker was selected by someone else. Choose another locker.' } });
        });
        await page.goto('/konto/schliessfach/p1');

        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await page.getByRole('button', { name: 'Fach 101-07, frei' }).click();
        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();

        await expect(page.getByRole('alert')).toContainText('Fach 101-07 wurde gerade von jemand anderem reserviert');
        await expect(page.getByRole('button', { name: 'Fach 101-07, belegt' })).toBeDisabled();
        await expect(page.getByRole('button', { name: /^1\. OG/ })).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: 'Schließfach reservieren' })).toBeDisabled();
    });

    test('does not blame another family when the locker went out of service meanwhile', async ({ page }) => {
        let map = demoLockerMap();
        await serveMap(page, () => map);
        await page.route('**/api/v1/holds', async route => {
            map = {
                ...map,
                units: map.units.map(unit => ({
                    ...unit,
                    compartments: unit.compartments.map(c => (c.id === 'l101-7' ? { ...c, status: 'out_of_service' as const } : c)),
                })),
            };
            await route.fulfill({ status: 409, json: { detail: 'This locker is not available.' } });
        });
        await page.goto('/konto/schliessfach/p1');

        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await page.getByRole('button', { name: 'Fach 101-07, frei' }).click();
        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();

        await expect(page.getByRole('alert')).toContainText('Fach 101-07 ist gerade nicht verfügbar');
        await expect(page.getByRole('alert')).not.toContainText('jemand anderem');
    });

    test('keeps the reservation on screen when the map cannot be refreshed afterwards', async ({ page }) => {
        const expires = new Date(Date.now() + 30 * 60000).toISOString();
        let reserved = false;
        await page.route('**/api/v1/pupils/p1/locker-map', route => (
            reserved ? route.fulfill({ status: 503 }) : route.fulfill({ json: demoLockerMap() })
        ));
        await page.route('**/api/v1/holds', async route => {
            reserved = true;
            await route.fulfill({ json: { id: 'h1', locker_id: 'l101-7', expires_at: expires } });
        });
        await page.goto('/konto/schliessfach/p1');

        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await page.getByRole('button', { name: 'Fach 101-07, frei' }).click();
        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();

        await expect(page.getByRole('alert')).toContainText('Die Verfügbarkeit der Fächer konnte nicht aktualisiert werden');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Reservierung aufheben' })).toBeVisible();
    });

    test('keeps an active reservation on screen when a background refresh fails', async ({ page }) => {
        await page.clock.install();
        const expires = new Date(Date.now() + 30 * 60000).toISOString();
        let failedLoads = 0;
        let failing = false;
        await page.route('**/api/v1/pupils/p1/locker-map', route => {
            if (!failing) return route.fulfill({ json: withHold(demoLockerMap(), 'l101-7', expires) });
            failedLoads += 1;
            return route.fulfill({ status: 503 });
        });
        await page.goto('/konto/schliessfach/p1');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();

        failing = true;
        await page.clock.fastForward(11000);
        await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));

        await expect.poll(() => failedLoads).toBeGreaterThan(0);
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Reservierung aufheben' })).toBeVisible();
    });

    test('frees the locker on screen after a release even when the map cannot be reloaded, and offers to reload', async ({ page }) => {
        const expires = new Date(Date.now() + 30 * 60000).toISOString();
        let failing = false;
        await page.route('**/api/v1/pupils/p1/locker-map', route => (
            failing ? route.fulfill({ status: 503 }) : route.fulfill({ json: withHold(demoLockerMap(), 'l101-7', expires) })
        ));
        await page.route('**/api/v1/holds/*/release', route => route.fulfill({ json: {} }));
        await page.goto('/konto/schliessfach/p1');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();

        failing = true;
        await page.getByRole('button', { name: 'Reservierung aufheben' }).click();

        await expect(page.getByRole('alert')).toContainText('Die Reservierung ist aufgehoben');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeHidden();
        await page.getByRole('button', { name: /^1\. OG/ }).click();
        await expect(page.getByRole('button', { name: 'Fach 101-07, frei' })).toBeEnabled();

        failing = false;
        await page.getByRole('button', { name: 'Neu laden' }).click();
        await expect(page.getByRole('alert')).toBeHidden();
    });

    test('unlocks the picker when the reservation expires even if the map cannot be reloaded', async ({ page }) => {
        await page.clock.install();
        const expires = new Date(Date.now() + 60000).toISOString();
        let failing = false;
        await page.route('**/api/v1/pupils/p1/locker-map', route => (
            failing ? route.fulfill({ status: 503 }) : route.fulfill({ json: withHold(demoLockerMap(), 'l101-7', expires) })
        ));
        await page.goto('/konto/schliessfach/p1');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();

        failing = true;
        await page.clock.fastForward(75000);

        await expect(page.getByRole('alert')).toContainText('Deine Reservierung ist abgelaufen');
        await expect(page.getByRole('alert')).toContainText('konnte nicht aktualisiert werden');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeHidden();
        await expect(page.getByRole('button', { name: 'Neu laden' })).toBeVisible();
    });

    test('expires a hold only once when the server still reports it because the device clock runs ahead', async ({ page }) => {
        await page.clock.install();
        const expires = new Date(Date.now() + 60000).toISOString();
        let loads = 0;
        await page.route('**/api/v1/pupils/p1/locker-map', route => {
            loads += 1;
            return route.fulfill({ json: withHold(demoLockerMap(), 'l101-7', expires) });
        });
        await page.goto('/konto/schliessfach/p1');
        await expect(page.getByRole('button', { name: 'Weiter zur Bezahlung' })).toBeVisible();
        const before = loads;

        await page.clock.fastForward(75000);
        await expect(page.getByRole('alert')).toContainText('Deine Reservierung ist abgelaufen');
        await page.clock.fastForward(60000);

        expect(loads - before).toBe(1);
    });
});
