const { test, expect } = require('@playwright/test');

const BASE_URL = process.env.HDVIA_BASE_URL;

async function assertHealthy(page, path) {
  const response = await page.goto(`${BASE_URL}${path}`, { waitUntil: 'domcontentloaded' });
  expect(response && response.status()).toBeLessThan(400);
  await expect(page.locator('body')).not.toContainText(/Internal Server Error|Traceback|Exception|Werkzeug/i);
}

test.describe('HDVIA launch gate - public UX', () => {
  for (const path of ['/', '/login', '/register', '/destinations', '/privacy', '/terms', '/doc-ngoai-tuyen']) {
    test(`public page ${path} is healthy`, async ({ page }) => {
      await assertHealthy(page, path);
    });
  }

  test('home exposes a clear primary AI travel action', async ({ page }) => {
    await assertHealthy(page, '/');
    const body = await page.locator('body').innerText();
    expect(body).toMatch(/HDVIA|AI|Hành trình|Du lịch/i);
  });

  test('anonymous users meet the intended journey and account access checks', async ({ request }) => {
    for (const path of ['/journey', '/tro-ly-huong-dan-vien', '/thuyet-minh', '/kho-nghe', '/tai-khoan']) {
      const response = await request.get(`${BASE_URL}${path}`, { maxRedirects: 0 });
      expect(response.status(), path).toBe(302);
      const redirect = new URL(response.headers().location, BASE_URL);
      expect(redirect.origin, path).toBe(new URL(BASE_URL).origin);
      expect(redirect.pathname, path).toMatch(/^\/(?:login|dang-nhap)$/);
    }
    const admin = await request.get(`${BASE_URL}/admin`, { maxRedirects: 0 });
    expect(admin.status()).toBe(403);
  });

  test('the selected runtime verifies its persistent PostgreSQL storage', async ({ request }) => {
    const response = await request.get(`${BASE_URL}/api/v1/auth/persistence`, { maxRedirects: 0 });
    expect(response.status()).toBe(200);
    const payload = await response.json();
    expect(payload.ok).toBe(true);
    const online = process.env.HDVIA_VERIFY_POSTGRES_RUNTIME === '1';
    expect(payload.backend).toBe(online ? 'postgres' : 'sqlite');
    expect(payload.persistent).toBe(online);
  });
});

test.describe('HDVIA launch gate - responsive', () => {
  for (const viewport of [
    { name: 'mobile', width: 390, height: 844 },
    { name: 'desktop', width: 1440, height: 900 },
  ]) {
    test(`${viewport.name} home renders without horizontal overflow`, async ({ page }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
      await expect(page.locator('body')).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
      expect(overflow).toBeFalsy();
    });
  }
});
