const assert = require('node:assert/strict');
const { test } = require('node:test');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const baseURL = process.env.CAMPUS_TEST_BASE_URL || 'http://127.0.0.1:8000';
const stamp = minute => '2026-12-05T12:' + minute + ':00+08:00';
const evidence = '充电盒内侧有蓝点';
const mapUrl = 'https://webapi.amap.com/maps?**';

function sdkDouble() {
  window.mapSpy = { serviceHost: window._AMapSecurityConfig?.serviceHost, overlays: [] };
  window.AMap = {
    Map: class {
      constructor(id) { this.canvas = document.getElementById(id); }
      on(type, callback) {
        if (type === 'complete') this.timer = setTimeout(callback, 0);
        if (type === 'click') this.canvas.onclick = () => callback({
          lnglat: { getLng: () => 115, getLat: () => 31 }
        });
      }
      off() { clearTimeout(this.timer); }
      getZoom() { return 17; }
      setCenter() {}
      setZoomAndCenter(_, position) { window.mapSpy.focus = position; }
      setFitView() {}
      add(overlays) {
        window.mapSpy.overlays = overlays.map(overlay => [overlay.center, overlay.radius]);
        for (const overlay of overlays) {
          if (overlay.content) this.canvas.append(overlay.content);
        }
      }
      remove(overlays) { for (const overlay of overlays) overlay.content?.remove(); }
    },
    Marker: class {
      constructor(options) { this.content = options.content || document.createElement('span'); }
      setMap() { this.content.remove(); }
    },
    Circle: class {
      constructor(options) { Object.assign(this, options); }
      setMap() {}
    }
  };
}

async function json(response, expected = 200) {
  const body = await response.json();
  assert.equal(response.status(), expected, JSON.stringify(body));
  return body;
}

async function signIn(context, role) {
  const email = role + '@example.edu';
  const { demo_code } = await json(await context.request.post('/api/auth/email/request-code', { data: { email } }));
  await json(await context.request.post('/api/auth/email/verify', { data: { email, code: demo_code } }));
}

async function write(context, url, data, status = 200, method = 'post') {
  const { csrf_token } = await json(await context.request.get('/api/me'));
  return json(await context.request[method](url, { data, headers: { 'X-CSRF-Token': csrf_token } }), status);
}

function point(lng) {
  return { location_precision: 'point', name: '模拟拾到位置', lng, lat: 30.54 };
}

async function findItem(page, name, options = {}) {
  await page.goto(options.lostId ? '/results.html?lost_id=' + options.lostId : '/results.html');
  if (!options.lostId) {
    await page.getByLabel('物品关键词').fill(name);
    await page.getByRole('button', { name: '搜索', exact: true }).click();
  }
  const card = page.locator('#result-list .record').filter({ has: page.getByRole('heading', { name, exact: true }) });
  await card.waitFor();
  return card;
}

async function applyFor(page, name, lostId) {
  const card = await findItem(page, name, { lostId });
  await card.getByRole('button', { name: '查看详情' }).click();
  await page.getByRole('button', { name: '这是我的' }).click();
  await page.getByLabel('认领说明与未公开特征').fill(evidence);
  await page.getByRole('button', { name: '提交认领' }).click();
  await page.waitForURL(/\/claims\/index\.html\?claim_id=\d+/);
  await page.getByText(evidence, { exact: true }).waitFor();
  return new URL(page.url()).searchParams.get('claim_id');
}

async function action(page, text, reason, value) {
  await page.getByRole('button', { name: text, exact: true }).click();
  if (reason) await page.getByLabel(reason).fill(value);
  const response = page.waitForResponse(response => response.request().method() === 'PATCH' && response.url().includes('/api/claims/'));
  await page.getByRole('button', { name: '确认操作', exact: true }).click();
  await json(await response);
  await page.getByText('操作已完成。', { exact: true }).waitFor();
}

test('按新版说明联调 A 登记、B 接口和 C 页面', { timeout: 120000 }, async t => {
  const browser = await chromium.launch({ executablePath: process.env.CAMPUS_TEST_BROWSER || undefined });
  t.after(() => browser.close());
  const contexts = Object.fromEntries(await Promise.all(['owner', 'finder', 'worker', 'stranger'].map(async role => {
    const context = await browser.newContext({ baseURL, viewport: { width: 1280, height: 850 } });
    await context.route(mapUrl, route => {
      const url = new URL(route.request().url());
      assert.equal(url.searchParams.get('v'), '2.0');
      return route.fulfill({ contentType: 'application/javascript', body: '(' + sdkDouble + ')();' });
    });
    await signIn(context, role);
    return [role, context];
  })));
  const { owner, finder, worker, stranger } = contexts;
  const [ownerPage, finderPage, deskPage, strangerPage] = await Promise.all(Object.values(contexts).map(context => context.newPage()));
  for (const page of [ownerPage, finderPage, deskPage, strangerPage]) page.setDefaultTimeout(10000);
  const desk = (await json(await owner.request.get('/api/desks'))).items[0];
  assert.ok(desk?.desk_id, '运行测试前需在独立演示库执行 seed-demo');
  const suffix = '-' + Date.now().toString(36);
  const near = '黑色耳机' + suffix;
  const far = '白色耳机' + suffix;
  const textPlace = '文字地点耳机' + suffix;
  const deskItem = '招领处测试雨伞' + suffix;
  const createFound = (name, location, occurred_at, category = 'electronics') =>
    write(finder, '/api/reports', { type: 'found', item_name: name, category, occurred_at, location }, 201);
  await createFound(near, { ...point(114.362), location_note: '不应公开的精确位置' }, stamp('45'));
  await createFound(far, point(114.375), stamp('00'));
  await createFound(textPlace, { location_precision: 'text', location_note: '不应公开的房间' }, stamp('35'));
  const deposit = await createFound(deskItem, point(114.362), stamp('40'), 'umbrella');
  let unknownId;

  await t.test('A 的未知地点登记跳转，C 可独立关闭时间和地点筛选', async () => {
    await ownerPage.goto('/');
    await ownerPage.locator('#item_name').fill('演示遗失耳机' + suffix);
    await ownerPage.getByText('电子产品', { exact: true }).click();
    await ownerPage.locator('#noticed_missing_at').fill('2026-12-05T13:00');
    await ownerPage.locator('#mode-unknown').click();
    await ownerPage.locator('#submit-btn').click();
    await ownerPage.waitForURL(/\/results\.html\?lost_id=\d+/);
    unknownId = Number(new URL(ownerPage.url()).searchParams.get('lost_id'));
    await ownerPage.getByText(/遗失地点未知/).waitFor();
    assert.equal(await ownerPage.locator('#use-time').isChecked(), false);
    assert.equal(await ownerPage.locator('#use-location').isChecked(), false);
    assert.deepEqual(await ownerPage.locator('#result-list h3').allTextContents(), [near, textPlace, far]);
    await ownerPage.locator('.map-pin').first().waitFor();
    assert.equal(await ownerPage.locator('.map-pin').count(), 2);
    assert.equal(await ownerPage.evaluate(() => window.mapSpy.serviceHost), baseURL + '/_AMapService');
    await ownerPage.locator('#result-list .record').first().getByRole('button', { name: '在地图定位' }).click();
    assert.deepEqual(await ownerPage.evaluate(() => window.mapSpy.focus), [114.362, 30.54]);
    await ownerPage.locator('.map-pin.is-selected').click();
    await ownerPage.locator('#map-records').getByRole('button', { name: near }).waitFor();
    assert.doesNotMatch(await ownerPage.locator('#result-list').innerText(), /不应公开/);

    const known = await write(owner, '/api/reports', {
      type: 'lost', item_name: '已知位置耳机' + suffix, category: 'electronics',
      last_seen_at: stamp('30'), location: point(114.362)
    }, 201);
    await findItem(ownerPage, near, { lostId: known.report_id });
    assert.equal(await ownerPage.locator('#found-after').inputValue(), '2026-12-05T12:30');
    assert.equal(await ownerPage.locator('#radius').inputValue(), '300');
    assert.deepEqual(await ownerPage.locator('#result-list h3').allTextContents(), [near]);
    await ownerPage.locator('.map-pin').first().waitFor();
    const overlays = await ownerPage.evaluate(() => window.mapSpy.overlays);
    assert.ok(overlays.some(([, radius]) => radius === 300));
    await ownerPage.locator('#campus-map').click({ position: { x: 240, y: 150 } });
    assert.equal(await ownerPage.locator('#center-lng').inputValue(), '115.000000');
    await ownerPage.getByRole('button', { name: '搜索', exact: true }).click();
    await ownerPage.getByRole('button', { name: '取消地点限制' }).click();
    await ownerPage.getByRole('heading', { name: textPlace }).waitFor();
    assert.equal(await ownerPage.getByRole('heading', { name: far }).count(), 0);
    await ownerPage.locator('#use-time').uncheck();
    await ownerPage.getByRole('button', { name: '搜索', exact: true }).click();
    await ownerPage.getByRole('heading', { name: far }).waitFor();
  });

  await t.test('点对点认领、补证、联系、越权拦截和双方确认', async () => {
    const id = await applyFor(ownerPage, near, unknownId);
    const url = '/claims/index.html?claim_id=' + id;
    await strangerPage.goto(url);
    await strangerPage.getByText('当前账号无权执行此操作。').waitFor();
    assert.equal(await strangerPage.getByText(evidence).count(), 0);
    await json(await stranger.request.get('/api/claims/' + id + '/messages'), 403);
    const competingId = await applyFor(strangerPage, near);
    await finderPage.goto(url);
    await action(finderPage, '要求补证', '需要补充什么？', '请描述保护套');
    await ownerPage.reload();
    await action(ownerPage, '提交补证', '补充的认领特征', '灰色织物保护套');
    await finderPage.reload();
    await action(finderPage, '通过核验');
    await write(finder, '/api/claims/' + competingId, { action: 'approve' }, 409, 'patch');
    await ownerPage.reload();
    await ownerPage.getByLabel('消息内容').fill('在公共大厅见面。');
    await ownerPage.getByRole('button', { name: '发送消息' }).click();
    await ownerPage.getByText('在公共大厅见面。').waitFor();
    await ownerPage.getByLabel('联系方式类型').selectOption('wechat');
    await ownerPage.getByLabel('我的联系方式').fill('demo_contact');
    await ownerPage.getByRole('button', { name: '共享我的联系方式' }).click();
    await ownerPage.getByText('微信号 · demo_contact').waitFor();
    await finderPage.reload();
    await finderPage.getByText('微信号 · demo_contact').waitFor();
    await ownerPage.getByRole('button', { name: '撤回我的微信号' }).click();
    await ownerPage.getByText('微信号 · demo_contact').waitFor({ state: 'detached' });
    await finderPage.reload();
    await action(finderPage, '确认已交出');
    await finderPage.getByText(/拾取者已确认交出 · 失主待确认收到/).waitFor();
    await ownerPage.reload();
    await action(ownerPage, '确认已收到');
    await ownerPage.getByText('已完成 · 已归还').waitFor();
    const again = await write(owner, '/api/claims/' + id, { action: 'confirm_received' }, 200, 'patch');
    assert.equal(again.status, 'completed');
    await strangerPage.reload();
    await strangerPage.getByText('已拒绝 · 已归还').waitFor();
    await ownerPage.goto('/claims/index.html');
    await ownerPage.getByText('认领核验通过').waitFor();
  });

  await t.test('招领处实物接收、公开领取地点、工作人员核验和交付', async () => {
    await write(finder, '/api/reports/' + deposit.report_id + '/deposit-request', { desk_id: desk.desk_id });
    const pending = await findItem(ownerPage, deskItem);
    await pending.getByText(/待交存/).waitFor();
    assert.equal(await pending.locator('.pickup').count(), 0);
    await strangerPage.goto('/desk/index.html');
    await strangerPage.getByText('当前账号没有招领处值班权限。').waitFor();
    await deskPage.goto('/desk/index.html');
    await deskPage.getByRole('button', { name: '确认接收', exact: true }).click();
    await deskPage.getByRole('button', { name: '已收到实物，确认接收' }).click();
    await deskPage.getByText(/已接收实物/).waitFor();
    const deposited = await findItem(ownerPage, deskItem);
    await deposited.getByText('领取地点 · ' + desk.name).waitFor();
    await deposited.getByText(/拾到地点/).waitFor();
    await ownerPage.getByLabel('领取地点').selectOption(String(desk.desk_id));
    await ownerPage.getByRole('button', { name: '搜索', exact: true }).click();
    await ownerPage.getByRole('heading', { name: deskItem }).waitFor();
    const id = await applyFor(ownerPage, deskItem);
    await deskPage.getByLabel('处理阶段').selectOption('review');
    await deskPage.getByRole('link', { name: '查看认领 #' + id }).click();
    await deskPage.getByText('领取地点 · ' + desk.name).waitFor();
    await action(deskPage, '通过核验');
    await deskPage.getByRole('link', { name: '返回值班处理' }).click();
    await deskPage.getByLabel('处理阶段').selectOption('pickup');
    await deskPage.getByRole('link', { name: '查看认领 #' + id }).click();
    await action(deskPage, '确认已现场交付');
    await deskPage.getByText('已完成 · 已归还').waitFor();
    await ownerPage.reload();
    await ownerPage.getByText('已完成 · 已归还').waitFor();
  });

  await t.test('未登录、底图不可用和窄屏', async () => {
    const guest = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
    await guest.route(mapUrl, route => route.abort());
    const page = await guest.newPage();
    await page.goto('/results.html?lost_id=' + unknownId);
    const login = page.getByRole('link', { name: '前往登录' });
    const loginUrl = new URL(await login.getAttribute('href'), baseURL);
    assert.equal(loginUrl.searchParams.get('next'), '/results.html?lost_id=' + unknownId);
    await page.getByText(/高德地图暂时无法加载/).waitFor();
    await page.getByLabel('物品关键词').fill(far);
    await page.getByRole('button', { name: '搜索', exact: true }).click();
    await page.getByRole('heading', { name: far }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (process.env.CAMPUS_TEST_SCREENSHOT) {
      await page.screenshot({ path: process.env.CAMPUS_TEST_SCREENSHOT, fullPage: true });
    }
    await guest.close();
  });
});
