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

  test('register -> logout -> login -> protected profile', async ({ page }) => {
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

    await page.goto(`${BASE_URL}/logout`, { waitUntil: 'domcontentloaded' });
    await page.goto(`${BASE_URL}/profile`, { waitUntil: 'domcontentloaded' });
    await expect(page).toHaveURL(/\/login(?:\?|$)/);
  });
});
