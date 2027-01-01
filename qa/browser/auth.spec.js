const { test, expect } = require('@playwright/test');

const BASE_URL = process.env.HDVIA_BASE_URL;
const LOGIN_PATH = /\/(?:login|dang-nhap)(?:\?|$)/;
const ASSISTANT_PATH = '/tro-ly-huong-dan-vien';

function qaCredentials() {
  const id = `${Date.now()}-${process.env.GITHUB_RUN_ID || 'local'}`;
  return {
    email: `hdvia.qa.${id}@example.com`,
    password: `HdvIA!Qa${String(id).replace(/[^0-9]/g, '').slice(-8)}X`,
    name: `HDVIA QA ${id}`,
  };
}

test.describe('HDVIA authentication smoke', () => {
  // All browser requests except the loopback app stay offline. Routing every
  // request with Playwright would also turn off HTTP caching for timing checks.
  test.use({
    serviceWorkers: 'block',
    proxy: { server: 'http://127.0.0.1:9', bypass: '127.0.0.1' },
  });

  test.beforeEach(async () => {
    if (!BASE_URL) throw new Error('The disposable local app origin is required.');
    const target = new URL(BASE_URL);
    if (target.protocol !== 'http:' || target.hostname !== '127.0.0.1' ||
        target.username || target.password || target.pathname !== '/' || target.search || target.hash) {
      throw new Error('Authentication QA may only modify the disposable local app.');
    }
  });

  test('guest language survives navigation without changing consent or sign-in target', async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('.guest-options a')).toHaveCount(4);
    await page.locator('#hdvia-header-menu summary').click();
    await page.locator('[data-display-preference="language"]').selectOption('en');
    await page.locator('.hdvia-menu-close').click();
    await expect(page.locator('.guest-options h2')).toHaveText(['HDVIA Assistant', 'AI Journey Planner', 'Explore Vietnam', 'Knowledge Hub']);
    await page.locator('.guest-options [href="/kham-pha"]').click();
    await expect(page.locator('input[name="next"]')).toHaveValue('/kham-pha');
    await expect(page.locator('h1').first()).toHaveText('Sign in to HDVIA');
    await page.locator('.register-cta').click();
    await expect(page.locator('.hdvia-registration')).toContainText('HDVIA 1.0 is free');
    await expect(page.locator('.register-policy input[required]')).toHaveCount(2);
    await expect(page.locator('.register-policy input:checked')).toHaveCount(0);
    await expect(page.locator('.register-policy a')).toHaveCount(3);
  });

  test('login page renders and invalid login is rejected safely', async ({ page }) => {
    await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();
    await expect(page.locator('button.login-submit')).toBeVisible();

    await page.locator('input[name="email"]').fill('hdvia.invalid.qa@example.com');
    await page.locator('input[name="password"]').fill('WrongPassword!123');
    await page.locator('button.login-submit').click();

    await expect(page).toHaveURL(LOGIN_PATH);
    await expect(page.locator('body')).toContainText('Email hoặc mật khẩu không đúng.');
  });

  test('register -> protected profile -> authenticated journey and conversation -> logout', async ({ page }) => {
    test.setTimeout(360000);
    const qa = qaCredentials();

    await page.goto(`${BASE_URL}/register`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('input[name="accept_policies"]')).toBeVisible();
    await expect(page.locator('input[name="name"]')).toBeVisible();
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();

    const role = page.locator('select[name="role"]');
    await expect(role).toBeVisible();
    await expect(role.locator('option')).toHaveCount(2);
    await expect(role.locator('option[value="user"]')).toHaveText('Người dùng HDVIA');
    await expect(role.locator('option[value="guide"]')).toHaveText('Hướng dẫn viên');
    await expect(role.locator('option[value="partner"]')).toHaveCount(0);
    await expect(page.locator('.hdvia-registration')).toContainText('HDVIA 1.0 miễn phí');
    await role.selectOption('user');

    await page.locator('input[name="accept_policies"]').check();
    await page.locator('input[name="accept_privacy"]').check();
    await page.locator('input[name="name"]').fill(qa.name);
    await page.locator('input[name="email"]').fill(qa.email);
    await page.locator('input[name="password"]').fill(qa.password);
    const registrationPath = new URL(page.url()).pathname;
    const [registration] = await Promise.all([
      page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).origin === new URL(BASE_URL).origin
        && /\/(?:register|dang-ky)$/.test(new URL(response.url()).pathname)),
      page.locator('button[type="submit"]').click(),
    ]);
    expect([302, 303]).toContain(registration.status());
    await page.waitForURL(url => url.pathname !== registrationPath, { waitUntil: 'domcontentloaded' });

    await expect(page).not.toHaveURL(LOGIN_PATH);
    await page.goto(`${BASE_URL}/profile`, { waitUntil: 'domcontentloaded' });
    await expect(page).not.toHaveURL(LOGIN_PATH);
    await expect(page.locator('body')).toContainText(/hồ sơ|tài khoản|HDVIA/i);
    await expect(page.locator('.profile-main h2')).toHaveText(qa.name);
    const adminAttempt = await page.goto(`${BASE_URL}/admin`, {waitUntil:'domcontentloaded'});
    expect(adminAttempt.status()).toBe(403);
    await page.goto(`${BASE_URL}/profile`, {waitUntil:'domcontentloaded'});
    await Promise.all([
      page.waitForURL(url => url.pathname !== '/profile' && url.pathname !== '/ho-so',
        { waitUntil: 'domcontentloaded' }),
      page.locator('.profile-page a[href="/dang-xuat"]').click(),
    ]);
    await page.goto(`${BASE_URL}/profile`, {waitUntil:'domcontentloaded'});
    await expect(page).toHaveURL(LOGIN_PATH);
    await page.locator('input[name="email"]').fill(qa.email);
    await page.locator('input[name="password"]').fill(qa.password);
    await Promise.all([
      page.waitForURL(url => !LOGIN_PATH.test(url.href), { waitUntil: 'domcontentloaded' }),
      page.locator('button.login-submit').click(),
    ]);
    await page.goto(`${BASE_URL}/profile`, {waitUntil:'domcontentloaded'});
    await expect(page.locator('.profile-main h2')).toHaveText(qa.name);
    console.log(JSON.stringify({check:'ordinary_user_registration_logout_relogin_admin_denied',passed:true}));
    await page.setViewportSize({width:390,height:844});


    // A redirect to login is NOT evidence that the journey workspace works.
    // Reuse this synthetic traveler rather than creating another account.
    const started = Date.now();
    const journeyResponse = await page.goto(`${BASE_URL}${ASSISTANT_PATH}`, {
      waitUntil: 'domcontentloaded', timeout: 15000,
    });
    expect(journeyResponse && journeyResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/tro-ly-huong-dan-vien(?:\?|$)/);
    await expect(page.locator('#journey-chat-form')).toBeVisible({ timeout: 5000 });
    await expect(page.locator('#query')).toBeVisible();
    const journeyMs = Date.now() - started;
    console.log(JSON.stringify({ check: 'authenticated_journey', duration_ms: journeyMs, target_ms: 3000, target_met: journeyMs <= 3000 }));

    // Bounded end-to-end smoke, same synthetic user. Record each category
    // independently; a successful ordinary answer cannot mask a slow route.
    const cases = [
      { name: 'destination', query: 'Giới thiệu Hội An', target: 5000, hard: 15000 },
      { name: 'history', query: 'Lịch sử Cố đô Huế', target: 5000, hard: 15000 },
      { name: 'food', query: 'Ẩm thực Đà Nẵng', target: 5000, hard: 15000 },
      { name: 'guide_script', query: 'Viết bài thuyết minh về Văn Miếu Quốc Tử Giám', target: 10000, hard: 20000 },
      { name: 'itinerary', query: 'Cho anh lịch trình Đà Nẵng - Hội An - Huế 3 Ngày', target: 15000, hard: 25000, route: ['Đà Nẵng', 'Hội An', 'Huế'] },
      { name: 'itinerary_short', query: 'Đà Nẵng - Huế - Hội An 3 ngày', target: 15000, hard: 25000, route: ['Đà Nẵng', 'Huế', 'Hội An'] },
      { name: 'itinerary_short_other', query: 'Hà Nội - Ninh Bình - Hạ Long 3 ngày', target: 15000, hard: 25000, route: ['Hà Nội', 'Ninh Bình', 'Hạ Long'] },
      { name: 'weather', query: 'Thời tiết Đà Nẵng 7 ngày tới', target: 15000, hard: 25000 },
    ];
    for (const sample of cases) {
      const button = page.locator('#journey-chat-form button[type="submit"]');
      await page.locator('#query').fill(sample.query);
      await expect(button).toBeEnabled({ timeout: 5000 });
      const queryStarted = Date.now();
      const pendingResponse = page.waitForResponse(
        response => new URL(response.url()).pathname === '/api/v1/conversation'
          && response.request().method() === 'POST',
        { timeout: sample.hard }
      );
      await button.click();
      const conversationResponse = await pendingResponse;
      expect(conversationResponse.status(), sample.name).toBe(200);
      const body = await conversationResponse.json();
      expect(body.ok, sample.name).toBe(true);
      expect(body.error || '', sample.name).toBe('');
      expect(String(body.answer || '').trim().length, sample.name).toBeGreaterThan(0);
      expect(body.result, sample.name).toBeTruthy();
      expect(body.result?.central_nervous_system?.stage, sample.name).not.toBe('CNS_DEGRADED');
      expect(body.result?.journey_intelligence_24?.status, sample.name).not.toBe('DEGRADED');
      if (sample.route) {
        expect(body.result.intent, sample.name).toBe('ITINERARY');
        expect(Array.isArray(body.result.days), sample.name).toBe(true);
        expect(body.result.days.length, sample.name).toBe(sample.route.length);
        for (let i = 0; i < sample.route.length; i++) {
          const names = (body.result.days[i].places || []).map(p => typeof p === 'string' ? p : p.name);
          expect(names, sample.name + ' day ' + (i + 1)).toContain(sample.route[i]);
        }
      }
      await expect(page.locator('#hdvia-chat-log .is-assistant').last()).toContainText(
        String(body.answer).replace(/\*\*([^*\n]+)\*\*/g, '$1').trim(), { timeout: 5000 }
      );
      const queryMs = Date.now() - queryStarted;
      console.log(JSON.stringify({ check: 'authenticated_conversation', category: sample.name, duration_ms: queryMs, target_ms: sample.target, target_met: queryMs <= sample.target }));
      expect.soft(queryMs, sample.name).toBeLessThanOrEqual(sample.target);
    }
    expect.soft(journeyMs, 'authenticated journey workspace').toBeLessThanOrEqual(3000);

    // Real attachment-to-conversation path using a synthetic public itinerary.
    // This is not a substitute for the original photo on an actual iPhone.
    const jpeg = await page.evaluate(() => {
      const c=document.createElement("canvas"); c.width=1500; c.height=550;
      const ctx=c.getContext("2d");ctx.fillStyle="white";ctx.fillRect(0,0,c.width,c.height);
      ctx.fillStyle="black";ctx.font="44px sans-serif";
      ["Ngày 1: Huế","08:00: Đại Nội Huế","Chiều: Chùa Thiên Mụ",
       "Ngày 2: Đà Nẵng","08:00: Biển Mỹ Khê","Chiều: Cầu Rồng"].forEach((line,i)=>ctx.fillText(line,35,70+i*75));
      return c.toDataURL("image/jpeg",0.95).split(",")[1];
    });
    await page.locator("#journey-photo-file").setInputFiles({name:"qa-tour.jpeg",mimeType:"image/jpeg",buffer:Buffer.from(jpeg,"base64")});
    await expect(page.locator("#journey-photo-preview")).toBeVisible();
    await page.locator("#query").fill("Hãy phân tích chương trình tour này");
    const conversation = page.waitForResponse(res =>
      new URL(res.url()).origin === new URL(BASE_URL).origin &&
      new URL(res.url()).pathname === "/api/v1/conversation" &&
      res.request().method() === "POST", {timeout:130000});
    await page.locator('#journey-chat-form button[type="submit"]').click();
    const attached = await conversation;
    expect(attached.status()).toBe(200);
    const submitted=attached.request().postDataJSON();
    expect(submitted.message).toMatch(/Ngày\s*1/i);
    expect(submitted.message).toMatch(/Ngày\s*2/i);
    expect(submitted.message).toContain("Huế");
    expect(submitted.message).toContain("Đà Nẵng");
    expect(submitted.context_token || "").toBe("");
    const parsed=await attached.json();
    expect(parsed.ok).toBe(true);
    expect(parsed.result.intent).toBe("ITINERARY");
    expect(parsed.result.days).toHaveLength(2);
    expect(parsed.result.days[0].places.map(p=>typeof p==="string"?p:p.name).join(" ")).toMatch(/Huế|Đại Nội/);
    expect(parsed.result.days[1].places.map(p=>typeof p==="string"?p:p.name).join(" ")).toMatch(/Đà Nẵng|Mỹ Khê/);
    await expect(page.locator("#journey-photo-preview")).toBeHidden();
    await expect(page.locator('#hdvia-chat-log .is-assistant').last()).toContainText(
      String(parsed.answer).replace(/\*\*([^*\n]+)\*\*/g,'$1').trim(),{timeout:10000});
    console.log(JSON.stringify({check:"jpeg_attachment_to_two_day_tour",passed:true}));

    await page.goto(`${BASE_URL}/logout`, { waitUntil: 'domcontentloaded' });
    await page.goto(`${BASE_URL}/profile`, { waitUntil: 'domcontentloaded' });
    await expect(page).toHaveURL(LOGIN_PATH);
  });
});
