import { expect, test, type Frame, type Page } from '@playwright/test';

// A real SumUp sandbox payment through the whole stack. It needs a stack with sandbox credentials and the
// seed_dashboard_scenarios data, so it only runs when SUMUP_SANDBOX_E2E is set.
test.skip(process.env.SUMUP_SANDBOX_E2E !== 'true', 'needs a stack with SumUp sandbox credentials');

// SumUp returns the guardian to LOCKER_FRONTEND_URL (localhost); the session cookie must be for the same host.
test.use({ baseURL: `http://localhost:${process.env.APP_PORT ?? '3100'}` });

// Frictionless 3-D Secure success in the SumUp sandbox; any future expiry and CVV are accepted.
const CARD = { number: '4200000000000091', expiry: '12/30', cvv: '123', name: 'Ada Beispiel' };

// SumUp renders each card field in its own iframe; find the frame that holds the named field.
async function cardField(page: Page, name: string) {
    let found: Frame | undefined;
    await expect.poll(async () => {
        for (const frame of page.frames()) {
            if (await frame.getByRole('textbox', { name, exact: true }).count()) {
                found = frame;
                return true;
            }
        }
        return false;
    }, { message: `SumUp card field "${name}"`, timeout: 30000 }).toBe(true);
    return found!.getByRole('textbox', { name, exact: true });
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
        await (await cardField(page, 'Cardholder name')).fill(CARD.name);
        await (await cardField(page, 'Card number')).pressSequentially(CARD.number);
        await (await cardField(page, 'Expiration date')).pressSequentially(CARD.expiry);
        await (await cardField(page, 'CVV')).pressSequentially(CARD.cvv);
        await page.getByRole('button', { name: /^Pay / }).click();
        // Leaving earlier, e.g. through SumUp's Exit link, would abandon the payment.
        await expect(page.getByText(/success|erfolgreich/i).first()).toBeVisible({ timeout: 60000 });
    });

    await test.step('Return to Spind and see the locker booked', async () => {
        if (!page.url().startsWith('http://localhost')) await page.locator('a[href^="http://localhost"]').first().click();
        await expect(page).toHaveURL(/\/konto$/, { timeout: 30000 });
        await expect(page.getByRole('status')).toHaveText('Bezahlung erfolgreich – das Fach ist gebucht.');
        await expect(page.getByRole('heading', { level: 2, name: 'Jonas Beispiel' })).toBeVisible();
        // Booked children get no booking offer any more.
        await expect(page.locator('.pp-compact-availability', { hasText: 'Jonas' })).toHaveCount(0);
    });
});
