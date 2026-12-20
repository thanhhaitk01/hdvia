import { chromium } from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';

const base = process.env.HDVIA_QA_BASE || 'http://127.0.0.1:8000';
const seed = [
  '/', '/journey', '/destinations', '/kinh-nghiem', '/cong-dong',
  '/ai-assistant', '/login', '/register', '/profile',
  '/guide/apply', '/admin', '/admin/users', '/admin/xac-minh',
  '/admin/phan-quyen', '/admin/guides', '/admin/doi-tac',
  '/admin/kho-du-lieu', '/admin/kho-du-lieu-8', '/admin/hoc-hoi-cap-nhat',
  '/admin/connect', '/admin/kinh-nghiem', '/admin/audit',
  '/dieu-khoan', '/chinh-sach', '/chinh-sach-du-lieu', '/data-deletion'
];

await fs.rm('qa-results', {recursive:true, force:true});
await fs.mkdir('qa-results', {recursive:true});

const browser = await chromium.launch({headless:true});
const devices = {
  pc: {width:1440,height:900,deviceScaleFactor:1,isMobile:false},
  mobile: {width:390,height:844,deviceScaleFactor:2,isMobile:true}
};

function abs(u) {
  try {
    const x = new URL(u, base);
    if (x.origin !== new URL(base).origin) return null;
    return x.pathname + x.search;
  } catch { return null; }
}

function isExpectedProtectedRoute(route, status) {
  return status === 401 || status === 403
    ? route === '/admin' || route.startsWith('/admin/')
    : false;
}

function isExpectedConsoleNoise(route, text) {
  return (route === '/admin' || route.startsWith('/admin/'))
    && /status of 403|403 \(FORBIDDEN\)/i.test(text);
}

const routes = new Set(seed);
const failures = [];
const consoleErrors = [];
const networkErrors = [];
const contrastWarnings = [];

for (const [deviceName, viewport] of Object.entries(devices)) {
  const context = await browser.newContext({
    viewport: {width:viewport.width, height:viewport.height},
    deviceScaleFactor: viewport.deviceScaleFactor,
    isMobile: viewport.isMobile,
    userAgent: viewport.isMobile
      ? 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'
      : undefined
  });
  const page = await context.newPage();

  page.on('console', msg => {
    if (msg.type() === 'error' && !isExpectedConsoleNoise(new URL(page.url()).pathname, msg.text())) {
      consoleErrors.push({device:deviceName,url:page.url(),text:msg.text()});
    }
  });

  page.on('requestfailed', req => {
    const failure = req.failure()?.errorText || 'unknown';
    // Chromium can report ORB for third-party image responses even when the
    // page itself is healthy. The application image resolver is expected to
    // avoid those URLs; keep this visible but do not let browser noise hide
    // the real route/API failures.
    if (failure !== 'net::ERR_BLOCKED_BY_ORB') {
      networkErrors.push({device:deviceName,url:page.url(),request:req.url(),failure});
    }
  });

  let routeIndex = 0;
  while (routeIndex < routes.size) {
    const route = [...routes][routeIndex++];
    const target = new URL(route, base).href;
    try {
      const response = await page.goto(target, {waitUntil:'domcontentloaded', timeout:30000});
      await page.waitForTimeout(300);
      const status = response?.status() ?? 0;

      if (status >= 400 && !isExpectedProtectedRoute(route, status)) {
        failures.push({device:deviceName,route,status,url:page.url()});
        continue;
      }

      if (status >= 400) continue;

      const links = await page.locator('a[href]').evaluateAll(as =>
        as.map(a => a.getAttribute('href')).filter(Boolean)
      );
      for (const href of links) {
        const p = abs(href);
        if (p && !p.startsWith('/static/') && !p.startsWith('/api/')) routes.add(p);
      }

      const overflow = await page.evaluate(() => ({
        docWidth: document.documentElement.scrollWidth,
        viewport: window.innerWidth
      }));
      if (overflow.docWidth > overflow.viewport + 2) {
        failures.push({
          device:deviceName,route,type:'horizontal-overflow',
          docWidth:overflow.docWidth,viewport:overflow.viewport,url:page.url()
        });
      }

      // Test the actual child text, not just its parent anchor color.
      if (route === '/login' || route === '/register') {
        const authContrast = await page.evaluate((route) => {
          const tests = route === '/login' ? [
            ['.social-google > b', '.social-google'],
            ['.social-facebook > b', '.social-facebook']
          ] : [
            ['#register-google > span:not(.provider-logo-wrap)', '#register-google'],
            ['#register-facebook > span:not(.provider-logo-wrap)', '#register-facebook'],
            ['.register-policy > span', '.auth > .card']
          ];
          const lum = (color) => {
            const m = color.match(/^rgba?\(([^)]+)\)$/);
            if (!m) return null;
            const channels = m[1].split(',').map(Number);
            if (channels.length > 3 && channels[3] < .95) return null;
            return channels.slice(0,3).map(x => x/255).map(x => x<=.04045?x/12.92:Math.pow((x+.055)/1.055,2.4)).reduce((sum,x,i)=>sum+x*[.2126,.7152,.0722][i],0);
          };
          return tests.flatMap(([label,bg]) => {
            const el=document.querySelector(label), surface=document.querySelector(bg);
            if (!el && (label.includes('google') || label.includes('facebook'))) return []; // Unconfigured providers are omitted.
            if (!el || !surface || !el.textContent.trim() || !el.getClientRects().length) return [{label,reason:'missing-visible-label'}];
            if (el.closest('[aria-disabled="true"]')) return [{label,reason:'unconfigured-provider-visible'}];
            const fg=getComputedStyle(el).color, back=getComputedStyle(surface).backgroundColor;
            const a=lum(fg), b=lum(back);
            const ratio=a===null||b===null?null:(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
            return ratio===null||ratio<4.5?[{label,fg,back,ratio}]:[];
          });
        }, route);
        for (const issue of authContrast) failures.push({device:deviceName,route,type:'auth-label-contrast',...issue});
      }

      const lowContrast = await page.evaluate(() => {
        const luminance = c => {
          const m = c.match(/rgba?\(([^)]+)\)/);
          if (!m) return null;
          const v = m[1].split(',').slice(0,3).map(x=>Number(x.trim())/255);
          const f = x => x<=0.03928 ? x/12.92 : Math.pow((x+0.055)/1.055,2.4);
          return 0.2126*f(v[0])+0.7152*f(v[1])+0.0722*f(v[2]);
        };
        const ratio = (a,b) => {
          const la=luminance(a), lb=luminance(b);
          if (la===null||lb===null) return 99;
          const hi=Math.max(la,lb), lo=Math.min(la,lb);
          return (hi+0.05)/(lo+0.05);
        };
        const out=[];
        for (const el of [...document.querySelectorAll('h1,h2,h3,p,a,button,label,small,strong')].slice(0,300)) {
          const s=getComputedStyle(el);
          if (s.display==='none'||s.visibility==='hidden'||!el.textContent?.trim()) continue;
          const r=ratio(s.color,s.backgroundColor);
          if (r < 3.0) out.push({
            tag:el.tagName,text:el.textContent.trim().slice(0,90),
            color:s.color,bg:s.backgroundColor,ratio:Number(r.toFixed(2))
          });
        }
        return out;
      });
      if (lowContrast.length) {
        contrastWarnings.push({
          device:deviceName,route,warnings:lowContrast.slice(0,20),url:page.url()
        });
      }

      const safe = route.replace(/[^a-z0-9]+/gi,'_').replace(/^_+|_+$/g,'').slice(0,80) || 'home';
      await page.screenshot({
        path:path.join('qa-results',deviceName+'_'+safe+'.png'),
        fullPage:true
      });
    } catch (e) {
      failures.push({device:deviceName,route,type:'exception',error:String(e),url:page.url()});
    }
  }
  await context.close();
}

await browser.close();

const summary = {
  base,
  routesDiscovered: routes.size,
  routes: [...routes].sort(),
  failures,
  consoleErrors,
  networkErrors,
  contrastWarnings,
  generatedAt: new Date().toISOString()
};
await fs.writeFile('qa-results/report.json', JSON.stringify(summary,null,2));

console.log(JSON.stringify({
  routes: summary.routesDiscovered,
  failures: failures.length,
  consoleErrors: consoleErrors.length,
  networkErrors: networkErrors.length,
  contrastWarnings: contrastWarnings.length
}, null, 2));

if (failures.length || consoleErrors.length || networkErrors.length) process.exit(1);
