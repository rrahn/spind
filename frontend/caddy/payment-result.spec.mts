import { expect, test, type Page } from '@playwright/test';
import type { Overview } from '../client/api/portal.ts';

test.use({ baseURL: `http://127.0.0.1:${process.env.APP_PORT ?? '3100'}` });

const CHECKOUT_URL = 'https://checkout.sumup.com/pay/a1';

async function serveOverview(page: Page, bookings: Overview['current_bookings'] = []) {
    await page.route('**/api/v1/overview', route => route.fulfill({ json: {
        guardian: { first_name: 'Ada', last_name: 'Beispiel', email: 'ada@example.invalid' },
        children: [], current_bookings: bookings, past_bookings: [], release: { open: true, school_year: '2027/28' },
    } }));
}

async function answerChecks(page: Page, status: 'failed' | 'closed') {
    await page.route('**/api/v1/payment-attempts/a1/check', route => route.fulfill({
        json: { id: 'a1', status, checkout_url: CHECKOUT_URL, booking_id: null },
    }));
}

test.describe('guardian returns from the payment page', () => {
    test('waits for a pending payment and then shows the booked locker on the overview', async ({ page }) => {
        await serveOverview(page, [{
            id: 'b1', pupil_id: 'p1', child_name: 'Mila Beispiel', locker: '101-03', location: 'Erdgeschoss',
            class_label: '7A', school_year: '2027/28', status: 'confirmed', booked_at: '2027-06-01T10:00:00Z',
            code_status: 'ready',
        }]);
        let booked = false;
        await page.route('**/api/v1/payment-attempts/a1/check', route => route.fulfill({ json: {
            id: 'a1', status: booked ? 'booked' : 'pending', checkout_url: CHECKOUT_URL, booking_id: booked ? 'b1' : null,
        } }));
        await page.goto('/konto/zahlung/a1');

        await expect(page.getByRole('status')).toContainText('Wir warten noch auf die Bestätigung');
        booked = true;

        // No click: the page checks again by itself.
        await expect(page).toHaveURL(/\/konto$/, { timeout: 10000 });
        await expect(page.getByRole('heading', { level: 2, name: 'Mila Beispiel' })).toBeVisible();
        await expect(page.getByText('Bezahlung erfolgreich – das Fach ist gebucht.')).toHaveCount(0);
    });

    test('offers the same checkout again after a declined payment', async ({ page }) => {
        await answerChecks(page, 'failed');
        await page.route(CHECKOUT_URL, route => route.fulfill({ contentType: 'text/html', body: '<h1>SumUp Checkout</h1>' }));
        await page.goto('/konto/zahlung/a1');

        await expect(page.getByRole('alert')).toContainText('Die Zahlung wurde abgelehnt.');
        await page.getByRole('button', { name: 'Erneut bezahlen' }).click();

        await expect(page).toHaveURL(CHECKOUT_URL);
    });

    test('sends the guardian back to choose a locker when the reservation ended unpaid', async ({ page }) => {
        await serveOverview(page);
        await answerChecks(page, 'closed');
        await page.goto('/konto/zahlung/a1');

        await expect(page.getByRole('alert')).toContainText('Die Reservierung ist abgelaufen. Es wurde nichts abgebucht.');
        await page.getByRole('link', { name: 'Fach neu wählen' }).click();

        await expect(page).toHaveURL(/\/konto$/);
    });

    test('lets the guardian check again when the payment service was unreachable', async ({ page }) => {
        await serveOverview(page);
        let reachable = false;
        await page.route('**/api/v1/payment-attempts/a1/check', route => (reachable
            ? route.fulfill({ json: { id: 'a1', status: 'booked', checkout_url: CHECKOUT_URL, booking_id: 'b1' } })
            : route.fulfill({ status: 503, json: { detail: 'unavailable' } })));
        await page.goto('/konto/zahlung/a1');

        await expect(page.getByRole('alert')).toContainText('Der Zahlungsdienst ist gerade nicht erreichbar.');
        reachable = true;
        await page.getByRole('button', { name: 'Erneut prüfen' }).click();

        await expect(page).toHaveURL(/\/konto$/);
    });
});
