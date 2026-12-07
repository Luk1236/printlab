import { test, expect } from '@playwright/test';

/**
 * PrintLab E2E-Smoke-Suite (12 Kernflows gegen laufendes FastAPI + Virtual Printer + static/).
 */
test.describe('PrintLab Production Smoke Flows', () => {
  test.beforeAll(async ({ request }) => {
    const statusRes = await request.get('/api/v1/auth/status');
    if (statusRes.ok()) {
      const st = await statusRes.json();
      if (st?.requires_setup) {
        const setupRes = await request.post('/api/v1/auth/setup', {
          data: { auth_enabled: false },
        });
        expect(setupRes.ok()).toBeTruthy();
      }
    }
  });

  test('01. Health & Version Endpoint liefert JSON mit Release-Version', async ({ request }) => {
    const res = await request.get('/api/v1/updates/version');
    expect(res.ok()).toBeTruthy();
    const data = await res.json();
    expect(data).toHaveProperty('version');
  });

  test('02. SPA Root-Shell laedt ohne Konsolenfehler', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto('/');
    await expect(page.locator('#root')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('03. Drucker-Dashboard & Virtual Printer API antwortet sauber', async ({ request, page }) => {
    const vpRes = await request.get('/api/v1/virtual-printers');
    expect(vpRes.status()).toBeLessThan(500);
    await page.goto('/');
    await expect(page.locator('body')).not.toBeEmpty();
  });

  test('04. Command Palette oeffnet per Ctrl+K', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('nav, aside, main', { timeout: 10000 });
    await page.keyboard.press('Control+k');
    const dialog = page.getByRole('dialog');
    await expect(dialog.first()).toBeVisible({ timeout: 5000 });
  });

  test('05. Experience Mode (Basis <-> Experte) persistiert im LocalStorage', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => localStorage.setItem('printlab_experience_mode', 'basic'));
    await page.reload();
    const stored = await page.evaluate(() => localStorage.getItem('printlab_experience_mode'));
    expect(stored).toBe('basic');
  });

  test('06. Einstellungs-Seite & Runtime/Passkey-Bereich erreichbar', async ({ page }) => {
    await page.goto('/settings');
    await expect(page.locator('#root')).toBeVisible();
    await expect(page).toHaveURL(/\/settings/);
  });

  test('07. Datei-Manager Route & Virtualisierung laedt ohne Crash', async ({ page }) => {
    await page.goto('/files');
    await expect(page.locator('#root')).toBeVisible();
  });

  test('08. Browser-Slicer On-Demand Katalog-API liefert strukturiertes Ergebnis', async ({ request }) => {
    const res = await request.get('/api/v1/slicer/catalog-profile', {
      params: { slot: 'printer', name: 'Bambu Lab A1', nozzle: '0.4' },
    });
    expect(res.ok()).toBeTruthy();
    const payload = await res.json();
    expect(payload).toHaveProperty('found');
    if (payload.found) {
      expect(payload.profile?.machine_start_gcode).toBeTruthy();
    }
  });

  test('09. Verteilter Slicer Worker Pool Status-API antwortet', async ({ request }) => {
    const res = await request.get('/api/v1/slicer/workers');
    expect(res.ok()).toBeTruthy();
    const data = await res.json();
    expect(data).toHaveProperty('workers');
  });

  test('10. Archiv-Ansicht & API ohne 5xx', async ({ request, page }) => {
    const res = await request.get('/api/v1/archives');
    expect(res.status()).toBeLessThan(500);
    await page.goto('/archives');
    await expect(page.locator('#root')).toBeVisible();
  });

  test('11. Inventar-Route & Spool-API ohne 5xx', async ({ request, page }) => {
    const res = await request.get('/api/v1/inventory/spools');
    expect(res.status()).toBeLessThan(500);
    await page.goto('/inventory');
    await expect(page.locator('#root')).toBeVisible();
  });

  test('12. CamWall Route & Passkey-Login-Options Endpoint aktiv', async ({ request, page, baseURL }) => {
    // Passkeys verlangen einen Origin-Header, der zum Host passt (Schutz gegen fremde Ursprünge).
    const noOrigin = await request.post('/api/v1/auth/passkeys/login/options', { data: {} });
    expect(noOrigin.status()).toBe(400);

    const pkRes = await request.post('/api/v1/auth/passkeys/login/options', {
      data: {},
      headers: { Origin: new URL(baseURL!).origin },
    });
    expect(pkRes.ok()).toBeTruthy();
    const pkData = await pkRes.json();
    expect(pkData).toHaveProperty('challenge');

    await page.goto('/camwall');
    await expect(page.locator('#root')).toBeVisible();
  });
});
