import { randomUUID } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';

const firstName = 'Mila';
const lastName = 'Guardian';
const password = 'Correct-test-password-523!';
const mailpit = `http://127.0.0.1:${process.env.MAIL_PORT ?? '8125'}`;

test.use({ baseURL: `http://127.0.0.1:${process.env.APP_PORT ?? '3100'}` });

async function expectGuardianAccount(page: Page, email: string) {
    await expect(page).toHaveURL('/konto');
    await page.getByLabel(`Kontomenü für ${firstName} ${lastName}`, { exact: true }).click();
    await expect(page.getByText(email, { exact: true })).toBeVisible();
}

test('guardian signs up, verifies email and signs in again through Caddy', async ({ page, browser, baseURL, request }) => {
    const email = `guardian-${randomUUID()}@example.invalid`;

    await test.step('Submit the guardian signup form', async () => {
        await page.goto('/registrieren');
        await page.getByLabel('Vorname', { exact: true }).fill(firstName);
        await page.getByLabel('Nachname', { exact: true }).fill(lastName);
        await page.getByLabel('E-Mail-Adresse', { exact: true }).fill(email);
        await page.getByLabel('Passwort', { exact: true }).fill(password);
        await page.getByRole('button', { name: 'Konto erstellen', exact: true }).click();
        await expect(page).toHaveURL('/registrieren/bestaetigen');
    });

    await test.step('Verify the account using the delivered email', async () => {
        let code = '';
        await expect.poll(async () => {
            const search = await request.get(`${mailpit}/api/v1/search`, {
                params: { query: `to:${email}` },
                timeout: 3_000,
            });
            await expect(search).toBeOK();
            const { messages }: { messages: { ID: string; To: { Address: string }[] }[] } = await search.json();
            const match = messages.find(message => message.To.some(recipient => recipient.Address === email));
            if (!match) return '';

            const response = await request.get(`${mailpit}/api/v1/message/${encodeURIComponent(match.ID)}`, {
                timeout: 3_000,
            });
            await expect(response).toBeOK();
            const { Text }: { Text: string } = await response.json();
            const verification = /^(\d{6})\r?$/m.exec(Text);
            if (!verification) throw new Error('Verification email did not contain a standalone six-digit code');
            code = verification[1];
            return code;
        }, { message: `Mailpit should receive a verification code for ${email}`, timeout: 10_000 }).toMatch(/^\d{6}$/);

        await page.getByLabel('6-stelliger Bestätigungscode', { exact: true }).fill(code);
        await page.getByRole('button', { name: 'E-Mail bestätigen', exact: true }).click();
        await expectGuardianAccount(page, email);
    });

    await test.step('Sign in from a fresh browser context', async () => {
        const loginPage = await browser.newPage({ baseURL });
        try {
            await loginPage.goto('/anmelden');
            await loginPage.getByLabel('E-Mail-Adresse', { exact: true }).fill(email);
            await loginPage.getByLabel('Passwort', { exact: true }).fill(password);
            await loginPage.getByRole('button', { name: 'Anmelden', exact: true }).click();
            await expectGuardianAccount(loginPage, email);
        } finally {
            await loginPage.close();
        }
    });
});
