import { expect, test } from '@playwright/test';
import type { Child } from '../client/api/portal.ts';

test.use({ baseURL: `http://127.0.0.1:${process.env.APP_PORT ?? '3100'}` });

const child: Child = {
    id: 'p1',
    first_name: 'Mila',
    last_name: 'Beispiel',
    class_id: 'c1',
    class_label: '7A',
    classroom: '101',
    can_book: true,
};

function overview(childState: Child) {
    return {
        guardian: { first_name: 'Ada', last_name: 'Beispiel', email: 'ada@example.invalid' },
        children: [childState],
        current_bookings: [],
        past_bookings: [],
        release: { open: true, school_year: '2027/28' },
    };
}

const classYears = [
    { id: 'y1', label: '2026/27', classes: [{ id: 'c1', label: '7A' }] },
    { id: 'y2', label: '2027/28', classes: [{ id: 'c2', label: '8B' }] },
];

test.describe('guardian edits child details', () => {
    test('edits name and class from a child card in one request and refreshes the overview', async ({ page }) => {
        let overviewRequests = 0;
        let updated = false;
        let saved: unknown;
        await page.route('**/api/v1/overview', route => {
            overviewRequests += 1;
            const currentChild = updated
                ? { ...child, first_name: 'Milena', class_id: 'c2', class_label: '8B', classroom: '202' }
                : child;
            return route.fulfill({ json: overview(currentChild) });
        });
        await page.route('**/api/v1/pupil-class-options', route => route.fulfill({ json: classYears }));
        await page.route('**/api/v1/pupils/p1', async route => {
            saved = route.request().postDataJSON();
            updated = true;
            await route.fulfill({ status: 200, json: { id: 'p1' } });
        });

        await page.goto('/konto');
        await page.getByRole('button', { name: 'Bearbeiten' }).click();
        const dialog = page.getByRole('dialog', { name: 'Angaben zu Mila bearbeiten' });
        await expect(dialog).toBeVisible();
        await expect(dialog.getByLabel('Vorname')).toHaveValue('Mila');
        await expect(dialog.getByLabel('Nachname')).toHaveValue('Beispiel');
        await expect(dialog.getByLabel('Schuljahr')).toHaveValue('y1');
        await expect(dialog.getByLabel('Klasse')).toHaveValue('c1');
        await dialog.getByLabel('Schuljahr').selectOption('y2');
        await dialog.getByLabel('Klasse').selectOption('c2');
        await dialog.getByLabel('Vorname').fill('Milena');
        const requestsBeforeSave = overviewRequests;
        await dialog.getByRole('button', { name: 'Speichern' }).click();

        await expect.poll(() => saved).toEqual({ first_name: 'Milena', last_name: 'Beispiel', class_id: 'c2' });
        await expect(page.getByRole('heading', { name: 'Milena Beispiel' })).toBeVisible();
        await expect(page.getByText('Klasse 8B · Raum 202')).toBeVisible();
        await expect.poll(() => overviewRequests).toBeGreaterThan(requestsBeforeSave);
    });

    test('asks to check the names or reload when a save without a class is rejected', async ({ page }) => {
        const unplacedChild = { ...child, class_id: null, class_label: null, classroom: null, can_book: false };
        await page.route('**/api/v1/overview', route => route.fulfill({ json: overview(unplacedChild) }));
        await page.route('**/api/v1/pupil-class-options', route => route.fulfill({ json: classYears }));
        await page.route('**/api/v1/pupils/p1', route => route.fulfill({ status: 404, json: { detail: 'Not Found' } }));

        await page.goto('/konto');
        await page.getByRole('button', { name: 'Bearbeiten' }).click();
        await page.getByRole('dialog').getByRole('button', { name: 'Speichern' }).click();

        await expect(page.getByRole('dialog').getByRole('alert'))
            .toHaveText('Die Angaben konnten nicht gespeichert werden. Bitte prüfe Vor- und Nachnamen oder lade die Seite neu.');
    });

    test('blocks booking for a child without a class and leads to the class dialog', async ({ page }) => {
        const unplacedChild = { ...child, class_id: null, class_label: null, classroom: null, can_book: false };
        let savedClassId: string | null | undefined;
        await page.route('**/api/v1/overview', route => route.fulfill({ json: overview(unplacedChild) }));
        await page.route('**/api/v1/pupil-class-options', route => route.fulfill({ json: [] }));
        await page.route('**/api/v1/pupils/p1', async route => {
            savedClassId = route.request().postDataJSON().class_id;
            await route.fulfill({ status: 200, json: { id: 'p1' } });
        });
        const hint = 'Bitte wähle zuerst eine Klasse für Mila Beispiel aus.';

        await page.goto('/konto');
        const book = page.getByRole('button', { name: 'Schließfach buchen' });
        await expect(book).toHaveAttribute('aria-disabled', 'true');
        await expect(book).toHaveAccessibleDescription(hint);
        await book.hover();
        await expect(page.getByRole('tooltip')).toHaveText(hint);
        // Playwright treats aria-disabled as not actionable; force mimics a guardian clicking anyway.
        await book.click({ force: true });
        await expect(page.getByRole('alert')).toContainText(hint);
        await page.getByRole('alert').getByRole('button', { name: 'Klasse auswählen' }).click();
        const dialog = page.getByRole('dialog');
        await expect(dialog.getByText('Für das Schuljahr sind noch keine Klassen hinterlegt. Bitte schau später noch einmal vorbei.')).toBeVisible();
        await dialog.getByRole('button', { name: 'Speichern' }).click();

        await expect.poll(() => savedClassId).toBeNull();
    });

    test('keeps the blocked-booking tooltip hoverable and dismissible with Escape', async ({ page }) => {
        const unplacedChild = { ...child, class_id: null, class_label: null, classroom: null, can_book: false };
        await page.route('**/api/v1/overview', route => route.fulfill({ json: overview(unplacedChild) }));

        await page.goto('/konto');
        const book = page.getByRole('button', { name: 'Schließfach buchen' });
        const tooltip = page.getByRole('tooltip');
        await book.hover();
        await expect(tooltip).toBeVisible();
        const buttonBox = (await book.boundingBox())!;
        const tooltipBox = (await tooltip.boundingBox())!;
        await page.mouse.move(buttonBox.x + buttonBox.width / 2, (buttonBox.y + tooltipBox.y + tooltipBox.height) / 2);
        await expect(tooltip).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(tooltip).toBeHidden();
        await page.mouse.move(0, 0);
        await book.hover();
        await expect(tooltip).toBeVisible();
    });

    test('takes a guardian of a bookable child to the locker picker', async ({ page }) => {
        await page.route('**/api/v1/overview', route => route.fulfill({ json: overview(child) }));
        await page.route('**/api/v1/pupils/p1/locker-map', route => route.fulfill({ status: 409, json: { detail: 'closed' } }));

        await page.goto('/konto');
        const book = page.getByRole('button', { name: 'Schließfach buchen' });
        await expect(book).not.toHaveAttribute('aria-disabled', 'true');
        await book.click();
        await expect(page).toHaveURL(/\/konto\/schliessfach\/p1$/);
    });

    test('describes the class requirement for screen readers when adding a child', async ({ page }) => {
        await page.route('**/api/v1/overview', route => route.fulfill({ json: overview(child) }));
        await page.route('**/api/v1/pupil-class-options', route => route.fulfill({ json: classYears }));

        await page.goto('/konto');
        await page.getByRole('button', { name: 'Kind hinzufügen' }).click();
        await expect(page.getByRole('dialog').getByLabel('Klasse'))
            .toHaveAccessibleDescription('Ein Schließfach kannst du erst buchen, wenn die Klasse bekannt ist.');
    });

    test('offers a blocked booking per child without a class and skips children already booked for the released year', async ({ page }) => {
        const unplaced = { ...child, class_id: null, class_label: null, classroom: null, can_book: false };
        const children = [
            { ...unplaced, id: 'p1', first_name: 'Mila' },
            { ...unplaced, id: 'p2', first_name: 'Jonas' },
            { ...unplaced, id: 'p3', first_name: 'Lena' },
        ];
        const booking = {
            id: 'b1', pupil_id: 'p3', child_name: 'Lena Beispiel', locker: '1-01', location: 'Erdgeschoss',
            class_label: '7A', school_year: '2027/28', status: 'confirmed', booked_at: '2027-06-01T10:00:00Z',
        };
        await page.route('**/api/v1/overview', route => route.fulfill({
            json: { ...overview(child), children, current_bookings: [booking] },
        }));

        await page.goto('/konto');
        const blocked = page.getByRole('button', { name: 'Schließfach buchen' });
        await expect(blocked).toHaveCount(2);
        await expect(blocked.nth(0)).toHaveAccessibleDescription('Bitte wähle zuerst eine Klasse für Mila Beispiel aus.');
        await expect(blocked.nth(1)).toHaveAccessibleDescription('Bitte wähle zuerst eine Klasse für Jonas Beispiel aus.');
    });

    test('shows no booking card once every child is booked for the released year', async ({ page }) => {
        const booking = {
            id: 'b1', pupil_id: 'p1', child_name: 'Mila Beispiel', locker: '1-01', location: 'Erdgeschoss',
            class_label: '7A', school_year: '2027/28', status: 'confirmed', booked_at: '2027-06-01T10:00:00Z', code_status: 'ready',
        };
        await page.route('**/api/v1/overview', route => route.fulfill({
            json: { ...overview({ ...child, can_book: false }), current_bookings: [booking] },
        }));

        await page.goto('/konto');
        await expect(page.getByRole('heading', { level: 2, name: 'Mila Beispiel' })).toBeVisible();
        await expect(page.locator('.pp-compact-availability')).toHaveCount(0);
    });
});
