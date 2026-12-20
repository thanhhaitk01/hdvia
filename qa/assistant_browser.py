"""Capture HDVIA screens and verify the assistant in a real local browser.

Requires Playwright and Pillow. Run from the repository using
`python -m qa.assistant_browser --browser chromium --output /path/out`.
Only synthetic accounts and a temporary local database are used.
"""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit
from unittest.mock import patch

from PIL import Image, ImageChops
from playwright.sync_api import expect, sync_playwright
from werkzeug.security import generate_password_hash
from werkzeug.serving import WSGIRequestHandler, make_server


ROOT = Path(__file__).resolve().parents[1]
AUDIT = (ROOT / 'qa/assistant-render-audit.js').read_text()
ZOOM_SPLIT_WORDS = r'''() => {
  const targets = document.querySelectorAll('.hdvia-reference-nav > a, .admin-mobile-top h1');
  const split = [];
  for (const target of targets) {
    const walker = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      for (const word of node.textContent.matchAll(/\S+/gu)) {
        const range = document.createRange();
        range.setStart(node, word.index);
        range.setEnd(node, word.index + word[0].length);
        if (range.getClientRects().length > 1) split.push(word[0]);
      }
    }
  }
  return split;
}'''
WORKSPACE = '/tro-ly-huong-dan-vien'
DRAFT = 'b5236806-8919-4979-8427-bb6b0a2c4119'
WIDTHS = (360, 390, 430, 768, 1024, 1280, 1536)
SCREENS = (
    ('home', '/', 'USER'), ('assistant', WORKSPACE + '?mode=auto', 'USER'),
    ('ask', WORKSPACE + '?mode=ask', 'USER'),
    ('journey', WORKSPACE + '?saved={saved}', 'GUIDE'), ('discover', WORKSPACE + '?mode=discover', 'GUIDE'),
    ('narration', WORKSPACE + '?mode=narration', 'GUIDE'), ('destination', '/thong-tin/hoi-an', None),
    ('knowledge', '/kho-nghe', 'USER'), ('exam', '/kho-nghe/thi-kien-thuc', None),
    ('profile', '/tai-khoan', 'GUIDE'), ('partner', '/tai-khoan', 'PARTNER'),
    ('admin', '/quan-tri', 'SUPER_ADMIN'), ('design', '/quy-chuan', None),
    ('login', '/dang-nhap', None), ('register', '/dang-ky', None),
    ('long-reading', f'/kho-nghe/thuyet-minh/{DRAFT}', 'GUIDE'),
)
EXTRA_SCREENS = (
    ('legacy-discover', '/kham-pha', 'USER'), ('legacy-operations', '/tac-nghiep', 'USER'),
    ('legacy-journey', '/hanh-trinh?saved={saved}', 'GUIDE'), ('legacy-ask', '/hoi-hdvia', 'USER'),
    ('legacy-narration', '/thuyet-minh', 'USER'), ('legacy-assistant', '/tro-ly-ai', 'USER'),
    ('profile-user', '/tai-khoan', 'USER'), ('profile-admin', '/tai-khoan', 'SUPER_ADMIN'),
    ('admin-users', '/quan-tri/thanh-vien', 'SUPER_ADMIN'), ('admin-roles', '/quan-tri/phan-quyen', 'SUPER_ADMIN'),
    ('admin-guides', '/quan-tri/huong-dan-vien', 'SUPER_ADMIN'), ('admin-identity', '/quan-tri/xac-minh', 'SUPER_ADMIN'),
    ('audit', '/quan-tri/nhat-ky', 'SUPER_ADMIN'),
    ('admin-partners', '/quan-tri/doi-tac', 'SUPER_ADMIN'), ('community', '/cong-dong', 'USER'),
    ('saved-narration', '/kho-nghe/thuyet-minh', 'USER'), ('offline-reader', '/doc-ngoai-tuyen', None),
    ('guide-form', '/tai-khoan/xac-minh-huong-dan-vien', 'USER'),
    ('partner-form', '/tai-khoan/xac-minh-doi-tac', 'USER'),
)


class QuietRequests(WSGIRequestHandler):
    def log(self, *args, **kwargs):
        pass


def seed(app, password):
    app.init_db()
    identities = {'USER': 'TRAVELER', 'GUIDE': 'GUIDE', 'PARTNER': 'TOUR_OPERATOR', 'SUPER_ADMIN': 'SUPER_ADMIN'}
    accounts = {}
    with closing(app.db()) as database:
        for role, identity in identities.items():
            email = f'visual-{role.lower()}@example.invalid'
            name = 'QA ' + ('Hướng dẫn viên với tên hiển thị dài để kiểm tra xuống dòng' if role == 'GUIDE' else role)
            user_id = database.execute('''INSERT INTO users(name,email,password_hash,role,trust_level,status,created_at)
                VALUES(?,?,?,?,?,'ACTIVE',?)''', (name, email, generate_password_hash(password), role, 'L2', app.now())).lastrowid
            database.execute('INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)',
                             (user_id, identity, 'UNVERIFIED' if role == 'USER' else 'VERIFIED'))
            accounts[role] = (user_id, email)
        places = [{"name": "Hội An", "lat": 15.88, "lon": 108.33}, {"name": "Huế", "lat": 16.46, "lon": 107.59}]
        days = [{'day': i, 'places': [place['name'] for place in places]} for i in range(1, 9)]
        title = 'Hành trình QA nhiều ngày từ Đà Nẵng qua Phố cổ Hội An và Quần thể Di tích Cố đô Huế'
        travel = {'title': title, 'days': days, 'places': places}
        itinerary = '\n'.join(f'Ngày {i}: Phố cổ Hội An và Quần thể Di tích Cố đô Huế' for i in range(1, 9))
        saved = database.execute('INSERT INTO journeys(user_id,title,itinerary,result_json,created_at) VALUES(?,?,?,?,?)',
                                 (accounts['GUIDE'][0], title, itinerary, json.dumps(travel), app.now())).lastrowid
        database.commit()
        from narration_drafts import save_version
        body = '\n\n'.join(f'Phần {i}. Nội dung thuyết minh giả lập về tuyến tham quan giữa Phố cổ Hội An và Quần thể Di tích Cố đô Huế. '
                             'Hướng dẫn viên dành thời gian cho khách quan sát, đặt câu hỏi và nghỉ trước khi chuyển điểm.'
                             for i in range(1, 25))
        assert save_version(database, accounts['GUIDE'][0], 1, {
            'draft_id': DRAFT, 'version_id': DRAFT, 'title': 'Bản thuyết minh QA dài có dấu tiếng Việt', 'body': body,
        }) == 'SAVED'
    return accounts, saved


@contextmanager
def local_website(folder):
    env = {key: value for key, value in os.environ.items() if not key.startswith(('HDVIA_', 'VERCEL'))}
    for name in ('DATABASE_URL', 'POSTGRES_URL', 'NEON_DATABASE_URL'):
        env.pop(name, None)
    env.update(HDVIA_RUNTIME_ROOT=str(folder), HDVIA_SECRET_KEY=secrets.token_urlsafe(32), HDVIA_AUTOMATION_STOP='1',
               HDVIA_PRODUCTION_LEDGER_READ='0', HDVIA_LIVE_GEOCODING='false', HDVIA_LIVE_WEATHER='false',
               HDVIA_JOURNEY_LIVE_FUSION='false', HDVIA_LIVE_ROUTING='false', HDVIA_AI_AUTO_ENRICH='0',
               HDVIA_SMART_KNOWLEDGE='0', HDVIA_JOURNEY_DEEP_RESEARCH='0')
    with patch.dict(os.environ, env, clear=True), patch('requests.sessions.Session.request', side_effect=OSError('QA offline')):
        import app

        password = secrets.token_urlsafe(18)
        accounts, saved = seed(app, password)
        server = make_server('127.0.0.1', 0, app.app, threaded=True, request_handler=QuietRequests)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        cookies = {}
        for role, (user_id, _) in accounts.items():
            client = app.app.test_client()
            with client.session_transaction() as session:
                session.update(uid=user_id, session_version=1)
            cookie = client.get_cookie(app.app.config['SESSION_COOKIE_NAME'])
            cookies[role] = {'name': cookie.key, 'value': cookie.value, 'url': origin, 'httpOnly': True}
        try:
            yield origin, cookies, saved, accounts['USER'][1], password
        finally:
            server.shutdown()
            thread.join(timeout=5)


def new_context(browser, origin, width, theme):
    touch = width <= 430
    context = browser.new_context(viewport={'width': width, 'height': 844 if touch else 960}, color_scheme=theme,
                                  has_touch=touch, is_mobile=touch, locale='vi-VN', device_scale_factor=1,
                                  service_workers='block')
    context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
    return context


def luminance(color):
    channels = [value / 255 for value in color]
    linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in channels]
    return sum(value * weight for value, weight in zip(linear, (.2126, .7152, .0722)))


def contrast(item, painted):
    back = painted.getpixel(tuple(item['pixel'])) if painted and item['pixel'] else item['background']
    fg = item['foreground']
    alpha = fg[3] if len(fg) == 4 else 1
    text = [channel * alpha + bottom * (1 - alpha) for channel, bottom in zip(fg, back)]
    lum = sorted((luminance(text), luminance(back)))
    return round((lum[1] + .05) / (lum[0] + .05), 2)


def inspect(page, screenshot):
    page.evaluate('document.fonts.ready')
    metrics = page.evaluate(AUDIT)
    card_overflow = page.evaluate('''() => {
      return Math.max(0, ...[...document.querySelectorAll('.journey-summary-metrics > div')].map(cell => {
        if (!cell.getClientRects().length) return 0;
        const box = cell.getBoundingClientRect();
        const row = cell.parentElement.getBoundingClientRect();
        return Math.max(row.left - box.left, box.right - row.right, cell.scrollWidth - cell.clientWidth);
      }));
    }''')
    page.screenshot(path=screenshot, animations='disabled', caret='hide')
    painted = None
    if any(item['pixel'] for item in metrics['samples']):
        style = page.add_style_tag(content='body * { -webkit-text-fill-color: transparent !important; text-shadow: none !important; }')
        try:
            painted = Image.open(BytesIO(page.screenshot(animations='disabled', caret='hide'))).convert('RGB')
        finally:
            style.evaluate('(node) => node.remove()')
    failures, minima = [], {}
    uncertain = 0
    for item in metrics['samples']:
        if item['painted'] and not item['pixel'] and item['group'] != 'boundary':
            uncertain += 1
            continue
        ratio = contrast(item, painted)
        group = item['group']
        minima[group] = min(minima.get(group, ratio), ratio)
        if ratio < item['threshold']:
            failures.append({k: item[k] for k in ('label', 'selector', 'group', 'threshold', 'foreground', 'background')} | {'ratio': ratio})
    return {'overflow': max(metrics['overflow'], card_overflow), 'journey_metric_overflow': card_overflow,
            'minima': minima, 'contrast_failures': failures,
            'painted_samples_outside_viewport': uncertain}


def flows(browser, origin, email, password, width):
    context = new_context(browser, origin, width, 'light')
    page = context.new_page()
    page.goto(origin + WORKSPACE + '?mode=ask&tag=1&tag=2', wait_until='domcontentloaded')
    assert urlsplit(page.url).path == '/dang-nhap'
    assert page.locator('input[name=accept_policies],input[name=accept_privacy]').count() == 2
    assert page.locator('.social-google, .social-facebook').count() == 0
    page.locator('#email').fill(email)
    page.locator('#password').fill(password)
    page.locator('.login-submit').click()
    page.wait_for_url('**/tro-ly-huong-dan-vien?mode=ask&tag=1&tag=2')
    assert page.locator('#assistant-mode').count() == 0
    assert not page.locator('#journey-tools').is_visible()
    page.locator('#query').fill('Tra cứu điểm đến Hội An')
    page.locator('.hdvia-nav-short').click()
    assert page.locator('#query').input_value() == 'Tra cứu điểm đến Hội An'
    assert not page.locator('#hdvia-narration-controls').is_visible()
    page.locator('#journey-attachment-plus').click()
    assert page.locator('#journey-camera-button').is_visible()
    page.keyboard.press('Escape')
    assert not page.locator('#journey-camera-button').is_visible()
    submit = page.locator('.journey-chat-submit')
    assert min(submit.bounding_box()[side] for side in ('width', 'height')) >= 44
    context.set_offline(True)
    submit.click()
    page.get_by_text('Mất kết nối', exact=False).last.wait_for()
    assert page.locator('#query').input_value() == 'Tra cứu điểm đến Hội An'
    context.set_offline(False)
    path = '**/api/v1/conversation'
    calls = []

    def transient(route):
        calls.append(route.request.post_data_json['request_id'])
        route.fulfill(status=503, json={'ok': False, 'error': 'QA thử lỗi API'})

    page.route(path, transient)
    submit.click()
    page.get_by_text('Chưa nhận được kết quả từ HDVIA.', exact=False).wait_for()
    assert page.locator('#query').input_value() == 'Tra cứu điểm đến Hội An'
    page.unroute(path, transient)
    with page.expect_response(lambda reply: urlsplit(reply.url).path == '/api/v1/conversation') as result:
        submit.click()
    reply = result.value
    assert reply.request.post_data_json['request_id'] == calls[0]
    assert reply.status == 200 and reply.json()['ok']
    adaptive_flows(page, origin, path)
    page.goto(origin + WORKSPACE + '?mode=narration', wait_until='domcontentloaded')
    assert page.locator('#hdvia-narration-controls').is_visible()
    page.locator('#query').fill('Nội dung đang soạn')
    page.locator('#narration-topic').fill('Phố cổ Hội An')
    page.locator('#hdvia-narration-request button').click()
    assert page.locator('#narration-request-status').is_visible()
    assert page.locator('#query').input_value() == 'Nội dung đang soạn'
    page.locator('.hdvia-header-menu summary').click()
    assert page.locator('.hdvia-menu-close').is_visible()
    page.keyboard.press('Escape')
    assert not page.locator('.hdvia-menu-close').is_visible()
    page.goto(origin + '/dang-xuat', wait_until='domcontentloaded')
    page.goto(origin + WORKSPACE, wait_until='domcontentloaded')
    assert urlsplit(page.url).path == '/dang-nhap'
    context.close()
    return 'PASS'


def adaptive_flows(page, origin, endpoint):
    """Exercise UI dispatch through the existing API schema with synthetic results."""
    page.goto(origin + WORKSPACE, wait_until='domcontentloaded')
    place = {'name': 'Hội An', 'lat': 15.88, 'lon': 108.33}
    destination = {**place, 'overview': 'Hồ sơ điểm đến QA'}
    paragraphs = ['Nội dung thuyết minh QA về Phố cổ Hội An.'] * 32
    scenarios = [
        ('EXPLANATION', {}, {}, []),
        ('DESTINATION_PROFILE', {'destination_context': [destination]}, {'places': [place]}, []),
        ('JOURNEY_WORKSPACE', {'title': 'Hành trình QA', 'places': [place], 'days': [
            {'day': 1, 'places': [place['name']]}
        ]}, {
            'places': [place], 'days': [{'day': 1, 'places': [place['name']]}],
            'plan_b': [{'day': 1, 'action': 'Dừng ở điểm nghỉ QA.'}],
        }, []),
        ('GUIDE_SCRIPT', {}, {}, [{'kind': 'GUIDE_SCRIPT', 'state': 'DRAFT', 'paragraphs': paragraphs}]),
        ('EXPLANATION', {}, {}, []),
        ('EXPLANATION', {}, {}, []),
    ]
    requests = []

    def respond(route):
        requests.append(route.request.post_data_json)
        kind, result, workspace, sections = scenarios[len(requests) - 1]
        route.fulfill(json={'ok': True, 'answer': 'Phản hồi QA', 'context_token': f'qa-{len(requests)}',
                            'result': result, 'workspace': workspace,
                            'replace_workspace': kind == 'JOURNEY_WORKSPACE',
                            'adaptive_content': {'schema_version': 1, 'kind': kind, 'sections': sections}})

    page.route(endpoint, respond)
    query = page.locator('#query')
    composer = page.locator('#journey-chat-form')
    for index, (kind, *_rest) in enumerate(scenarios[:4]):
        query.fill(f'Yêu cầu QA {index + 1}')
        page.locator('.journey-chat-submit').click()
        page.locator(f'[data-content-kind="{kind}"]').wait_for()
        expect(composer).to_have_attribute('aria-busy', 'false')
        assert requests[index]['context_token'] == (f'qa-{index}' if index else '')
        if kind == 'EXPLANATION':
            assert not page.locator('#journey-tools').is_visible()
        elif kind == 'DESTINATION_PROFILE':
            assert page.get_by_text('Hồ sơ điểm đến QA', exact=True).is_visible()
            assert not page.locator('#journey-itinerary').is_visible()
            assert not page.locator('[data-mobile-target="thoi-tiet"]').is_visible()
        elif kind == 'JOURNEY_WORKSPACE':
            assert page.locator('#journey-itinerary h3', has_text='Hành trình QA').is_visible()
            assert page.locator('[data-mobile-target="du-phong"]').is_visible()
        else:
            assert page.locator('.hdvia-adaptive-section[open] .hdvia-narration-text p').count() == len(paragraphs)
            assert page.locator('#journey-itinerary').is_visible()
            page.get_by_role('button', name='Chế độ đọc').click()
            assert page.get_by_role('dialog').is_visible()
            page.get_by_role('button', name='Thoát chế độ đọc').click()
            page.get_by_role('button', name='Biên tập', exact=True).click()
            page.get_by_role('textbox', name='Nội dung thuyết minh').fill('Bản đã biên tập để lưu vào Kho nghề.')
            page.get_by_role('button', name='Lưu phiên bản trong phiên này').click()
            with page.expect_response('**/api/v1/narration/drafts') as save:
                page.get_by_role('button', name='Lưu vào Kho nghề').click()
            assert save.value.ok and save.value.json()['ok']
            page.get_by_text('Đã lưu phiên bản cá nhân.', exact=True).wait_for()
            page.get_by_role('button', name='Tùy chọn soạn thuyết minh').click()
            assert page.locator('#hdvia-narration-controls[open]').is_visible()

    page.locator('#journey-document-file').set_input_files({
        'name': 'qa-ghi-chu.txt', 'mimeType': 'text/plain',
        'buffer': 'Ghi chú QA về địa danh Hội An.'.encode(),
    })
    query.fill('Đọc ghi chú này')
    page.locator('.journey-chat-submit').click()
    expect(composer).to_have_attribute('aria-busy', 'false', timeout=30000)
    assert requests[4]['context_token'] == ''
    assert 'Ghi chú QA' in requests[4]['message']
    query.fill('Quay lại hành trình đang làm')
    page.locator('.journey-chat-submit').click()
    expect(composer).to_have_attribute('aria-busy', 'false')
    assert requests[5]['context_token'] == 'qa-4'
    assert page.locator('#journey-itinerary').is_visible()

    page.set_viewport_size({'width': 844, 'height': 390})
    expect(page.locator('.hdvia-nav-short')).to_be_visible()
    expect(page.locator('.hdvia-nav-full')).to_be_hidden()
    page.set_viewport_size({'width': 390, 'height': 420})
    query.fill('Nội dung đang nhập khi vùng hiển thị thu nhỏ')
    query.focus()
    page.evaluate('scrollTo(0, Math.round(document.documentElement.scrollHeight / 2))')
    send = page.locator('.journey-chat-submit').bounding_box()
    header = page.locator('.hdvia-reference-header').bounding_box()
    assert header['y'] >= -1 and header['y'] < 2, header
    assert header['height'] < send['y'] <= send['y'] + send['height'] <= 421, send
    page.unroute(endpoint, respond)


def compare(output, reference, image):
    current = Image.open(output / image).convert('RGB')
    expected = Image.open(reference / image).convert('RGB')
    if current.size != expected.size:
        return 1
    delta = ImageChops.difference(current, expected).convert('L').histogram()
    return round(sum(delta[21:]) / (current.width * current.height), 5)


def run(browser, origin, cookies, saved, args, result):
    rows = result['screens']
    for width in ((390, 1280) if args.quick else WIDTHS):
        screens = SCREENS + (EXTRA_SCREENS if width in (390, 1280) else ())
        for theme in ('light', 'dark'):
            context = new_context(browser, origin, width, theme)
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(error.name))
            for name, path, role in screens:
                path = path.format(saved=saved)
                if args.screens and name not in args.screens:
                    continue
                if args.legacy_base and path.startswith(WORKSPACE):
                    path = path.replace(WORKSPACE, '/hanh-trinh', 1)
                context.clear_cookies()
                if role:
                    context.add_cookies([cookies[role]])
                errors.clear()
                response = page.goto(origin + path, wait_until='domcontentloaded')
                image = f'{name}-{width}-{theme}.png'
                observation = inspect(page, args.output / image)
                record = {'screen': name, 'path': path, 'final_url': urlsplit(page.url).path, 'language': 'vi',
                          'width': width, 'theme': theme, 'image': image, 'http': response.status,
                          'browser_errors': list(errors), **observation}
                record['response_start_ms'] = page.evaluate('Math.round(performance.getEntriesByType("navigation")[0]?.responseStart || 0)')
                if args.reference:
                    record['pixels_changed_ratio'] = compare(args.output, args.reference, image)
                if width in (390, 1280) and name in ('assistant', 'journey', 'narration', 'profile', 'admin', 'login'):
                    page.evaluate("document.documentElement.style.zoom = '2'")
                    record['zoom_200_overflow'] = page.evaluate('Math.max(0, document.documentElement.scrollWidth - innerWidth)')
                    record['zoom_200_split_words'] = page.evaluate(ZOOM_SPLIT_WORDS)
                    zoom_image = f'zoom200-{image}'
                    page.screenshot(path=args.output / zoom_image, animations='disabled', caret='hide')
                    record['zoom_200_image'] = zoom_image
                rows.append(record)
                (args.output / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
            context.close()
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', choices=('chromium', 'chrome', 'webkit'), default='chromium')
    parser.add_argument('--executable')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--reference', type=Path)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--screens', nargs='+')
    parser.add_argument('--skip-flows', action='store_true')
    parser.add_argument('--legacy-base', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT))
    with TemporaryDirectory(dir=args.output.parent) as folder, local_website(Path(folder)) as site, sync_playwright() as driver:
        origin, cookies, saved, email, password = site
        if args.browser == 'webkit':
            browser = driver.webkit.launch(executable_path=args.executable)
        else:
            browser = driver.chromium.launch(executable_path=args.executable or ('/usr/bin/chromium' if args.browser == 'chromium' else None),
                                             channel='chrome' if args.browser == 'chrome' and not args.executable else None,
                                             args=['--no-sandbox', '--no-proxy-server'])
        result = {'sha': sha, 'dirty': dirty, 'browser': args.browser, 'version': browser.version, 'screens': [],
                  'interaction_tests': 'not run yet'}
        rows = run(browser, origin, cookies, saved, args, result)
        output = args.output / 'result.json'
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
        result['interaction_tests'] = 'not selected' if args.skip_flows else flows(browser, origin, email, password, 390)
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
        browser.close()
    failures = Counter()
    for row in rows:
        failures['http'] += row['http'] != 200
        failures['reflow'] += row['overflow'] > 2 or row.get('zoom_200_overflow', 0) > 2
        failures['zoom_words'] += len(row.get('zoom_200_split_words', []))
        failures['script'] += bool(row['browser_errors'])
        failures['contrast'] += len(row['contrast_failures'])
        failures['visual'] += row.get('pixels_changed_ratio', 0) > .01
    print(json.dumps({'images': len(rows), 'failures': failures, 'interactions': result['interaction_tests']}))
    return int(any(failures.values()))


if __name__ == '__main__':
    raise SystemExit(main())
