const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, webkit, devices } = require("playwright");

const itinerary = [
  "Tour Hà Giang 4 ngày",
  "Ngày 1: Hà Giang", "08:00: Tham quan Hà Giang.",
  "Ngày 2: Hà Giang – Đồng Văn", "08:00–10:00: Xe Hà Giang → Đồng Văn.", "10:30: Tham quan Phố cổ Đồng Văn.",
  "Ngày 3: Đồng Văn – Mèo Vạc", "08:00–10:00: Xe Đồng Văn → Mèo Vạc.", "10:30: Tham quan Mèo Vạc.",
  "Ngày 4: Mèo Vạc – Hà Giang", "09:00–11:00: Xe Mèo Vạc → Hà Giang.",
].join("\n");

function measureText(root) {
  function rgba(value) {
    if (!value.startsWith("rgb")) throw new Error("Unsupported computed color: " + value);
    const values = value.match(/[\d.]+/g).map(Number);
    return [...values.slice(0, 3), values[3] ?? 1];
  }
  function paint(foreground, background) {
    return background.map((channel, index) => foreground[index] * foreground[3] + channel * (1 - foreground[3]));
  }
  function luminance(channels) {
    return channels.reduce((total, channel, index) => {
      const value = channel / 255;
      return total + [0.2126, 0.7152, 0.0722][index] *
        (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    }, 0);
  }
  function background(element) {
    const layers = [];
    for (let node = element; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.backgroundImage !== "none") return null;
      const color = rgba(style.backgroundColor);
      layers.push(color);
      if (color[3] === 1) break;
    }
    return layers.reverse().reduce((composite, layer) => paint(layer, composite), [255, 255, 255]);
  }
  return [...root.querySelectorAll("*")].flatMap(element => {
    const text = [...element.childNodes].filter(node => node.nodeType === Node.TEXT_NODE)
      .map(node => node.textContent).join("").trim();
    if (!text || !element.getClientRects().length) return [];
    const style = getComputedStyle(element);
    if (style.visibility !== "visible") return [];
    const base = background(element);
    const ink = rgba(style.color);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.667 && Number(style.fontWeight) >= 700);
    const foreground = base && luminance(paint(ink, base));
    const surface = base && luminance(base);
    const ratio = base && (Math.max(foreground, surface) + 0.05) / (Math.min(foreground, surface) + 0.05);
    return [{
      element: element.tagName.toLowerCase(),
      className: typeof element.className === "string" ? element.className : "",
      text: text.slice(0, 110),
      ink: style.color,
      background: base?.map(channel => Math.round(channel)),
      ratio,
      minimum: large ? 3 : 4.5,
    }];
  });
}

async function run() {
  const [origin, target, engine, output] = process.argv.slice(2);
  assert(["127.0.0.1", "localhost"].includes(new URL(origin).hostname));
  assert.match(target, /^[0-9a-f]{40}$/);
  assert(["chrome", "chromium", "webkit"].includes(engine));
  fs.mkdirSync(output, {recursive: true});

  const isWebKit = engine === "webkit";
  const executablePath = process.env.HDVIA_QA_CHROMIUM;
  const browser = isWebKit ? await webkit.launch() : await chromium.launch({
    ...(executablePath ? {executablePath} : engine === "chrome" ? {channel: "chrome"} : {}),
    args: ["--disable-background-networking"],
  });
  const results = [];
  await usingBrowser(browser, async () => {
    const context = await browser.newContext({
      ...(isWebKit ? devices["iPhone 13"] : {}),
      viewport: {width: 390, height: 844},
      deviceScaleFactor: 1,
      serviceWorkers: "block",
    });
    await context.route("**/*", route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const version = await (await context.request.get(origin + "/__version")).json();
    assert.equal(version.commit, target);
    await page.goto(origin + "/dang-nhap");
    await page.locator("#email").fill("hg-" + engine + "@example.invalid");
    await page.locator("#password").fill("qa-fixture-password");
    await Promise.all([
      page.waitForURL(url => url.pathname === "/tai-khoan"),
      page.locator(".login-submit").click(),
    ]);
    await page.evaluate(() => localStorage.setItem("hdvia-display-theme", "light"));
    await page.goto(origin + "/hanh-trinh");
    const response = page.waitForResponse(r =>
      new URL(r.url()).pathname === "/api/v1/conversation" && r.request().method() === "POST");
    await page.locator("#query").fill(itinerary);
    await page.locator("#query").press("Enter");
    const received = await response;
    assert.equal(received.status(), 200);
    const result = await received.json();
    assert.equal(result.original_itinerary, itinerary);
    assert.equal(result.adaptive_content.kind, "JOURNEY_WORKSPACE");
    assert.equal(result.result.days.length, 4);
    assert.ok(result.workspace.journey_id);
    const card = page.locator("#journey-itinerary .journey-overview-card");
    const itineraryTab = page.locator("a[data-mobile-target=journey-itinerary]");
    await itineraryTab.click();
    await card.waitFor();
    await card.screenshot({path: path.join(output, engine + "-after-submit-390-light.png")});
    const afterSubmit = await card.evaluate(measureText);
    assert(afterSubmit.some(row => row.text === "4 ngày"));
    const expectedLabel = "Điểm đã nhận diện (không phải tuyến)";
    const instantLabel = await card.locator(".journey-summary-metrics span").last().textContent();
    await page.locator("a[data-mobile-target=journey-map]").click();
    const map = page.locator("#workspace-map-content");
    await map.waitFor();
    assert.equal(await map.locator("polyline").count(), 0, "Unconfirmed journey must not show a route line");
    for (const [preference, system, effective] of [
      ["light", "dark", "light"], ["dark", "light", "dark"],
      ["system", "light", "light"], ["system", "dark", "dark"],
    ]) {
      await page.emulateMedia({colorScheme: system});
      await page.evaluate(theme => localStorage.setItem("hdvia-display-theme", theme), preference);
      // Reopen the durable server-side itinerary in each theme.
      await page.goto(origin + "/hanh-trinh?saved=" + result.workspace.journey_id);
      for (const width of [360, 390, 768, 1280, 1536]) {
        await page.setViewportSize({width, height: width < 768 ? 844 : 864});
        const opener = page.locator("a[data-mobile-target=journey-itinerary]");
        if (await opener.isVisible() && !(await card.isVisible())) await opener.click();
        await card.waitFor();
        await page.evaluate(() => document.fonts.ready);
        assert.equal(await page.locator("html").evaluate(root => getComputedStyle(root).colorScheme), effective);
        assert.match(await card.locator(".journey-summary-metrics").innerText(), /4 ngày/);
        assert.equal(await card.locator(".journey-day-intel").count(), 4);
        const values = await card.evaluate(measureText);
        const routeLabel = await card.locator(".journey-summary-metrics span").last().textContent();
        assert(values.some(row => row.text === "4 ngày"));
        assert(values.some(row => row.text === "Hồ sơ tác nghiệp HDV"));
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
        if ((width === 390 || width === 1536) && preference !== "system") {
          await card.screenshot({path: path.join(output, engine + "-" + width + "-" + preference + ".png")});
        }
        results.push({preference, system, effective, width, overflow, routeLabel, values});
      }
    }
    const broken = results.flatMap(row => row.values
      .filter(value => value.ratio === null || value.ratio < value.minimum)
      .map(value => ({width: row.width, preference: row.preference, effective: row.effective, ...value})));
    const receipt = {target, engine, version: browser.version(), conversationStatus: received.status(),
      instantLabel, afterSubmit, results, broken, errors};
    fs.writeFileSync(path.join(output, engine + ".json"), JSON.stringify(receipt, null, 2));
    assert.equal(errors.length, 0, JSON.stringify(errors));
    assert.equal(results.filter(row => row.overflow).length, 0, "Horizontal overflow in populated workspace");
    assert.equal(broken.length, 0, JSON.stringify(broken.slice(0, 12)));
    assert.deepEqual(afterSubmit.filter(row => row.ratio === null || row.ratio < row.minimum), []);
    assert.equal(instantLabel, expectedLabel);
    assert(results.every(row => row.routeLabel === expectedLabel), "Saved view must label recognized stops");
    console.log(JSON.stringify({target, engine, checks: results.length, failedContrast: broken.length}));
  });
}

async function usingBrowser(browser, callback) {
  try {
    await callback();
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
