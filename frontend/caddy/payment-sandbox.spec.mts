import { expect, test, type Frame, type Page } from '@playwright/test';

// A real SumUp sandbox payment through the whole stack. It needs a stack with sandbox credentials and the
// seed_dashboard_scenarios data, so it only runs when SUMUP_SANDBOX_E2E is set.
test.skip(process.env.SUMUP_SANDBOX_E2E !== 'true', 'needs a stack with SumUp sandbox credentials');

// SumUp returns the guardian to LOCKER_FRONTEND_URL (localhost); the session cookie must be for the same host.
test.use({ baseURL: `http://localhost:${process.env.APP_PORT ?? '3100'}` });

// Frictionless 3-D Secure success in the SumUp sandbox; any future expiry and CVV are accepted.
const CARD = { number: '4200000000000091', expiry: '12/30', cvv: '123', name: 'Ada Beispiel' };

async function cardForm(page: Page): Promise<Page | Frame> {
    const number = /Kartennummer|Card number/i;
    await expect.poll(async () => {
        for (const frame of page.frames()) {
            if (await frame.getByLabel(number).count()) return true;
        }
        return false;
    }, { timeout: 30000 }).toBe(true);
    for (const frame of page.frames()) {
        if (await frame.getByLabel(number).count()) return frame;
    }
    return page;
}

test('guardian pays a reserved locker with a sandbox card and sees it booked', async ({ page }) => {
    test.setTimeout(180000);

    await test.step('Sign in and reserve a locker for Jonas', async () => {
        await page.goto('/anmelden');
        await page.getByLabel('E-Mail-Adresse', { exact: true }).fill('verified-parent@example.invalid');
        await page.getByLabel('Passwort', { exact: true }).fill('Synthetic-scenario-password-2027');
        await page.getByRole('button', { name: 'Anmelden', exact: true }).click();
        await page.locator('.pp-compact-availability', { hasText: 'Jonas' }).getByRole('button', { name: 'Schließfach buchen' }).click();
        await page.getByRole('button', { name: /^Fach .*, frei$/ }).first().click();
        await page.getByRole('button', { name: 'Schließfach reservieren' }).click();
        await page.getByRole('button', { name: 'Weiter zur Bezahlung' }).click();
        await page.getByRole('button', { name: 'Bezahlen' }).click();
        await expect(page).toHaveURL(/sumup\.com/, { timeout: 30000 });
    });

    await test.step('Pay on the SumUp hosted checkout', async () => {
        await page.waitForLoadState('networkidle');
        await test.info().attach('sumup-checkout.html', { body: await page.content(), contentType: 'text/html' });
        await test.info().attach('sumup-frames.txt', { body: page.frames().map(frame => frame.url()).join('\n'), contentType: 'text/plain' });
        const form = await cardForm(page);
        await form.getByLabel(/Kartennummer|Card number/i).fill(CARD.number);
        await form.getByLabel(/Ablauf|Gültig|Expir/i).fill(CARD.expiry);
        await form.getByLabel(/CVV|CVC|Prüfnummer|Sicherheits/i).fill(CARD.cvv);
        const name = form.getByLabel(/Name/i);
        if (await name.count()) await name.first().fill(CARD.name);
        await page.getByRole('button', { name: /Bezahlen|Pay/i }).click();
    });

    await test.step('Return to Spind and see the locker booked', async () => {
        const back = page.getByRole('link', { name: /zurück|back|Händler|merchant|Website/i });
        await back.or(page.getByRole('button', { name: /zurück|back/i })).first().click({ timeout: 60000 });
        await expect(page).toHaveURL(/\/konto$/, { timeout: 30000 });
        await expect(page.getByRole('status')).toHaveText('Bezahlung erfolgreich – das Fach ist gebucht.');
    });
});
