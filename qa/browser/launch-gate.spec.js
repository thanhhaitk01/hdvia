const { test, expect } = require('@playwright/test');

const BASE_URL = process.env.HDVIA_BASE_URL || 'https://hdvia.vn';

async function assertHealthy(page, path) {
  const response = await page.goto(`${BASE_URL}${path}`, { waitUntil: 'domcontentloaded' });
  expect(response && response.status()).toBeLessThan(400);
  await expect(page.locator('body')).not.toContainText(/Internal Server Error|Traceback|Exception|Werkzeug/i);
}

test.describe('HDVIA launch gate - public UX', () => {
  for (const path of ['/', '/login', '/register', '/destinations', '/journey', '/ai-assistant', '/knowledge', '/privacy', '/terms']) {
    test(`public page ${path} is healthy`, async ({ page }) => {
      await assertHealthy(page, path);
    });
  }

  test('home exposes a clear primary AI travel action', async ({ page }) => {
    await assertHealthy(page, '/');
    const body = await page.locator('body').innerText();
    expect(body).toMatch(/HDVIA|AI|Hành trình|Du lịch/i);
  });

  test('journey page has no obvious broken-state markers', async ({ page }) => {
    await assertHealthy(page, '/journey');
    const body = await page.locator('body').innerText();
    expect(body).not.toMatch(/404|500|không tìm thấy|lỗi hệ thống/i);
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
