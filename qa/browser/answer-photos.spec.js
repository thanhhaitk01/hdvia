const { test, expect } = require('@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

// Only the form and chat transport are fixtures. Selection, static JPEGs,
// styles, WebCrypto and the full submit handler run from the current checkout.
const origin = process.env.HDVIA_BASE_URL || '';
const isolated = process.env.HDVIA_QA_LOCAL_WEBKIT === '1' && /^http:\/\/127\.0\.0\.1:\d+$/.test(origin);
if (isolated) {
  test.use({serviceWorkers: 'block'});
  for (const width of [390, 1366]) {
    test('reviewed answer photographs and credits at ' + width, async ({ page }) => {
      const cases = JSON.parse(execFileSync('python3', ['-B', '-m', 'qa.browser.answer_photo_cases'], {
        cwd: path.resolve(__dirname, '../..'), encoding: 'utf8', timeout: 15000,
        env: {...process.env, HDVIA_AUTOMATION_STOP: '1', HDVIA_TASK_CHECKPOINT_BACKEND: 'file'},
      }));
      expect(cases.filter(c => c.label === 'exact').length).toBeGreaterThanOrEqual(6);
      const forbidden = [], pageErrors = [], assets = [];
      let current;
      await page.setViewportSize({width, height: 844});
      page.on('pageerror', e => pageErrors.push(e.message));
      await page.route('**/*', route => {
        const request = route.request();
        const {origin: host, pathname} = new URL(request.url());
        if (host === origin && pathname === '/qa-answer-photo-form') {
          return route.fulfill({contentType: 'text/html; charset=utf-8', body:
            `<!doctype html><html lang="vi"><meta name="viewport" content="width=device-width">
              <link rel="icon" href="data:,">
              <link rel="stylesheet" href="/static/hdvia-1-0-approved-shell.css">
              <section class="journey-page"><div id="hdvia-chat-log" class="hdvia-chat-log"></div>
              <form id="journey-chat-form"><textarea id="query"></textarea><button type="submit">Gửi</button></form>
              </section><script src="/static/hdvia-journey-chat.js"></script></html>`});
        }
        if (host === origin && pathname === '/api/v1/conversation' && request.method() === 'POST' &&
            current && request.postDataJSON().message === current.question) {
          return route.fulfill({json: current.reply});
        }
        if (host === origin && request.method() === 'GET') {
          if (['/static/hdvia-1-0-approved-shell.css', '/static/hdvia-journey-chat.js'].includes(pathname)) {
            return route.continue();
          }
          if (pathname === current?.reply.answer_illustrations[0]?.url &&
              /^\/static\/answer-photos\/[a-f0-9]{64}\.jpg$/.test(pathname)) {
            assets.push(pathname);
            if (current.label === 'replaced') {
              return route.fulfill({status: 200, contentType: 'image/jpeg', body: Buffer.from('wrong revision')});
            }
            if (current.label === 'missing') return route.fulfill({status: 404, body: ''});
            return route.continue();
          }
        }
        forbidden.push(request.url());
        return route.abort();
      });
      await page.goto(origin + '/qa-answer-photo-form');

      // Reuse a genuine allowed response for the broken-asset controls.
      const turns = [...cases, {...cases[0], label: 'replaced', visible: false},
        {...cases[0], label: 'missing', visible: false}, cases[0]];
      const form = page.locator('#journey-chat-form');
      const replies = page.locator('#hdvia-chat-log .hdvia-chat-message.is-assistant');
      let shown = 0;
      for (const [index, item] of turns.entries()) {
        current = item;
        const before = assets.length;
        await page.locator('#query').fill(item.question);
        await form.evaluate(node => node.requestSubmit());
        await expect(replies, item.label).toHaveCount(index + 1);
        await expect(form).toHaveAttribute('aria-busy', 'false');
        const reply = replies.nth(index);
        await expect(reply.locator(':scope > p').first(), item.label).toHaveText(item.reply.answer);
        await expect(reply.locator('[data-place-image], .ai-knowledge-image-wrap')).toHaveCount(0);
        const figure = reply.locator('figure.hdvia-answer-photo');
        const photo = item.reply.answer_illustrations[0];
        if (item.visible) {
          ++shown;
          await expect(figure, item.label).toBeVisible();
          const img = figure.locator('img');
          await expect(img).toHaveAttribute('alt', photo.caption);
          const view = await img.evaluate(el => {
            const box = el.getBoundingClientRect();
            return {decoded: el.complete && el.naturalWidth > 0,
              fits: box.left >= 0 && box.right <= innerWidth && box.width > 0 && box.height > 0,
              checked: el.src.startsWith('data:image/jpeg;base64,')};
          });
          expect(view, item.label).toEqual({decoded: true, fits: true, checked: true});
          await expect(figure.locator('figcaption')).toContainText(String(photo.year));
          const dateText = photo.date_type === 'published' ? 'chưa xác nhận năm chụp' : 'Chụp';
          await expect(figure.locator('figcaption')).toContainText(dateText);
          await expect(figure.locator('figcaption')).toContainText(photo.artist);
          await expect(figure.locator('figcaption')).toContainText(photo.license);
          await expect(figure.locator('figcaption a').first()).toHaveAttribute('href', photo.source_url);
          await expect(figure.locator('figcaption a').last()).toHaveAttribute('href', photo.license_url);
          await expect(figure.locator('a').first()).toHaveAttribute('rel', 'noopener noreferrer');
        } else {
          // Count hidden figures as failures too. Previous turns must stay intact.
          await expect(figure, item.label).toHaveCount(0);
          await expect(reply.locator('img')).toHaveCount(0);
        }
        const attempted = item.visible || ['replaced', 'missing'].includes(item.label);
        expect(assets.slice(before), item.label).toEqual(attempted ? [photo.url] : []);
        await expect(page.locator('figure.hdvia-answer-photo')).toHaveCount(shown);
        expect(forbidden, item.label).toEqual([]);
        expect(pageErrors, item.label).toEqual([]);
      }
    });
  }
}
