const { test, expect } = require('@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

// Local CI only. The form and chat transport are fixtures. The catalogue,
// script, stylesheet and static JPEG responses come from the current checkout.
const isolated = process.env.HDVIA_QA_LOCAL_WEBKIT === '1' &&
  /^http:\/\/127\.0\.0\.1:\d+$/.test(process.env.HDVIA_BASE_URL || '');
if (isolated) {
  for (const width of [390, 1366]) {
    test('reviewed answer photographs and credits at ' + width, async ({ page }) => {
      const photos = JSON.parse(execFileSync('python3', ['-c',
        'import json, answer_photos as p; print(json.dumps([p.credit(x) for x in p.CATALOGUE]))'
      ], {cwd: path.resolve(__dirname, '../..'), encoding:'utf8'}));
      expect(photos.length).toBeGreaterThanOrEqual(6);
      await page.setViewportSize({width, height: 844});
      await page.route('**/qa-answer-photo-form', route => route.fulfill({
        contentType:'text/html; charset=utf-8',
        body:`<!doctype html><html lang="vi"><meta name="viewport" content="width=device-width">
          <link rel="stylesheet" href="/static/hdvia-1-0-approved-shell.css">
          <div id="hdvia-chat-log"></div>
          <form id="journey-chat-form"><textarea id="query"></textarea><button type="submit">Gửi</button></form>
          <script src="/static/hdvia-journey-chat.js"></script></html>`
      }));
      await page.route('**/api/v1/conversation', route => {
        const q = route.request().postDataJSON().message;
        const photo = photos.find(p => q === 'Cho xem ảnh ' + p.entity_name);
        return route.fulfill({json:{
          ok:true, answer:photo.caption, answer_illustrations:[photo], replace_workspace:false,
          result:{intent:'MEDIA', data_status:'REFERENCE',
            subjects:[{entity_id:photo.entity_id, name:photo.entity_name}], places:[]}
        }});
      });
      await page.goto('/qa-answer-photo-form');
      for (const [index, photo] of photos.entries()) {
        await page.locator('#query').fill('Cho xem ảnh ' + photo.entity_name);
        await page.locator('form').evaluate(form => form.requestSubmit());
        const figure = page.locator('#hdvia-chat-log figure.hdvia-answer-photo').nth(index);
        await expect(figure).toBeVisible();
        const img = figure.locator('img');
        await expect(img).toHaveAttribute('alt', photo.caption);
        const view = await img.evaluate(el => ({
          decoded: el.complete && el.naturalWidth > 0,
          fits: el.getBoundingClientRect().left >= 0 && el.getBoundingClientRect().right <= innerWidth,
          checked: el.src.startsWith('data:image/jpeg;base64,')
        }));
        expect(view).toEqual({decoded:true, fits:true, checked:true});
        await expect(figure.locator('figcaption')).toContainText(String(photo.year));
        await expect(figure.locator('figcaption')).toContainText(photo.artist);
        await expect(figure.locator('figcaption a').first()).toHaveAttribute('href',photo.source_url);
        await expect(figure.locator('figcaption a').last()).toHaveAttribute('href',photo.license_url);
      }
      await expect(page.locator('figure.hdvia-answer-photo')).toHaveCount(photos.length);
    });
  }
}
