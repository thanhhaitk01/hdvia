const { test, expect } = require('@playwright/test');

const BASE_URL = process.env.HDVIA_BASE_URL || 'https://hdvia.vn';

function qaCredentials() {
  const id = `${Date.now()}-${process.env.GITHUB_RUN_ID || 'local'}`;
  return {
    email: `hdvia.qa.${id}@example.com`,
    password: `HdvIA!Qa${String(id).replace(/[^0-9]/g, '').slice(-8)}X`,
    name: `HDVIA QA ${id}`,
  };
}

test.describe('HDVIA authentication smoke', () => {
  test('login page renders and invalid login is rejected safely', async ({ page }) => {
    await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();
    await expect(page.locator('button.login-submit')).toBeVisible();

    await page.locator('input[name="email"]').fill('hdvia.invalid.qa@example.com');
    await page.locator('input[name="password"]').fill('WrongPassword!123');
    await page.locator('button.login-submit').click();

    await expect(page).toHaveURL(/\/login(?:\?|$)/);
    await expect(page.locator('body')).toContainText(/đăng nhập|tài khoản|mật khẩu|không/i);
  });

  test('register -> protected profile -> authenticated journey and conversation -> logout', async ({ page }) => {
    test.setTimeout(90000);
    const qa = qaCredentials();

    await page.goto(`${BASE_URL}/register`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('input[name="accept_policies"]')).toBeVisible();
    await expect(page.locator('input[name="name"]')).toBeVisible();
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();

    const role = page.locator('select[name="role"]');
    await expect(role).toBeVisible();
    await expect(role.locator('option')).toHaveCount(3);
    await expect(role.locator('option[value="user"]')).toHaveText('Người dùng HDVIA');
    await expect(role.locator('option[value="guide"]')).toHaveText('Hướng dẫn viên');
    await expect(role.locator('option[value="partner"]')).toHaveText('Đối tác');
    await role.selectOption('user');

    await page.locator('input[name="accept_policies"]').check();
    await page.locator('input[name="name"]').fill(qa.name);
    await page.locator('input[name="email"]').fill(qa.email);
    await page.locator('input[name="password"]').fill(qa.password);
    await page.locator('button[type="submit"]').click();

    await page.waitForLoadState('domcontentloaded');
    const urlAfterRegister = page.url();

    if (/\/login(?:\?|$)/.test(urlAfterRegister)) {
      await page.locator('input[name="email"]').fill(qa.email);
      await page.locator('input[name="password"]').fill(qa.password);
      await page.locator('button.login-submit').click();
      await page.waitForLoadState('domcontentloaded');
    }

    await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
    await page.goto(`${BASE_URL}/profile`, { waitUntil: 'domcontentloaded' });
    await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
    await expect(page.locator('body')).toContainText(/hồ sơ|tài khoản|HDVIA/i);

    // A redirect to login is NOT evidence that the journey workspace works.
    // Reuse this synthetic traveler rather than creating another account.
    const started = Date.now();
    const journeyResponse = await page.goto(`${BASE_URL}/journey`, {
      waitUntil: 'domcontentloaded', timeout: 15000,
    });
    expect(journeyResponse && journeyResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/journey(?:\?|$)/);
    await expect(page.locator('#journey-chat-form')).toBeVisible({ timeout: 5000 });
    await expect(page.locator('#query')).toBeVisible();
    const journeyMs = Date.now() - started;
    console.log(JSON.stringify({ check: 'authenticated_journey', duration_ms: journeyMs, target_ms: 3000, target_met: journeyMs <= 3000 }));

    // One ordinary knowledge query; no paid provider-specific operation or load test.
    await page.locator('#query').fill('Giới thiệu Hội An');
    const queryStarted = Date.now();
    const pendingResponse = page.waitForResponse(
      response => new URL(response.url()).pathname === '/api/v1/conversation'
        && response.request().method() === 'POST',
      { timeout: 20000 }
    );
    await page.locator('#journey-chat-form button[type="submit"]').click();
    const conversationResponse = await pendingResponse;
    expect(conversationResponse.status()).toBe(200);
    const body = await conversationResponse.json();
    expect(body.ok).toBe(true);
    expect(body.error || '').toBe('');
    expect(String(body.answer || '').trim().length).toBeGreaterThan(0);
    expect(body.result).toBeTruthy();
    expect(body.result?.central_nervous_system?.stage).not.toBe('CNS_DEGRADED');
    expect(body.result?.journey_intelligence_24?.status).not.toBe('DEGRADED');
    await expect(page.locator('#hdvia-chat-log .is-assistant').last()).toContainText(
      String(body.answer).trim(), { timeout: 5000 }
    );
    const queryMs = Date.now() - queryStarted;
    console.log(JSON.stringify({ check: 'authenticated_conversation', duration_ms: queryMs, target_ms: 5000, target_met: queryMs <= 5000 }));
    // Separate hard timeout from the tighter target; log actual latency for review.
    expect(journeyMs).toBeLessThanOrEqual(10000);
    expect(queryMs).toBeLessThanOrEqual(15000);

    await page.goto(`${BASE_URL}/logout`, { waitUntil: 'domcontentloaded' });
    await page.goto(`${BASE_URL}/profile`, { waitUntil: 'domcontentloaded' });
    await expect(page).toHaveURL(/\/login(?:\?|$)/);
  });
});
