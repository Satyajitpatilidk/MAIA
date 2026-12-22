// Run with Node after the production build. Requires playwright-core and Python backend dependencies.
const { chromium } = require('playwright-core');
const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict');
const root = path.resolve(__dirname, 'dist/misa-web/browser');
const backend = path.resolve(__dirname, '../backend');
const bridge = require('node:child_process').spawn(
  process.env.PYTHON || 'python',
  ['-u', 'scripts/role_browser_fixture.py'],
  {
    cwd: backend,
    env: { ...process.env, PYTHONPATH: backend },
    stdio: ['pipe', 'pipe', 'inherit'],
  },
);
const pending = new Map();
let serial = 0;
require('node:readline')
  .createInterface({ input: bridge.stdout })
  .on('line', (line) => {
    const response = JSON.parse(line);
    pending.get(response.id)(response);
    pending.delete(response.id);
  });
bridge.on('exit', () => {
  for (const done of pending.values()) done(null);
});
const origin = 'http://localhost:4200';
async function routeRequest(route) {
  const req = route.request(),
    url = new URL(req.url()),
    p = url.pathname;
  if (url.origin === 'http://localhost:8000' && p.startsWith('/api/v1/')) {
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-headers': 'authorization,content-type',
      'access-control-allow-methods': 'GET,POST,PATCH,PUT,DELETE,OPTIONS',
    };
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const data = await new Promise((done) => {
      const id = ++serial;
      pending.set(id, done);
      bridge.stdin.write(
        JSON.stringify({
          id,
          url: p + url.search,
          method: req.method(),
          body: req.postData(),
          headers: {
            authorization: req.headers().authorization || '',
            'content-type': 'application/json',
          },
        }) + '\n',
      );
    });
    if (!data) return route.abort();
    return route.fulfill({
      status: data.status,
      headers,
      contentType: data.mime,
      body: Buffer.from(data.body, 'base64'),
    });
  }
  if (url.origin !== origin) return route.abort();
  const file = path.join(root, path.basename(p));
  return route.fulfill({
    path: fs.existsSync(file) && fs.statSync(file).isFile() ? file : path.join(root, 'index.html'),
  });
}
async function api(page, url, method = 'GET', body) {
  return page.evaluate(
    async ({ url, method, body }) => {
      const r = await fetch('http://localhost:8000/api/v1' + url, {
        method,
        headers: {
          authorization: 'Bearer ' + sessionStorage.getItem('misa_token'),
          'content-type': 'application/json',
        },
        body: JSON.stringify(body),
      });
      return { status: r.status, data: await r.json() };
    },
    { url, method, body },
  );
}
async function checkCredentials(browser, sa) {
  const button = (page, name) => page.getByRole('button', { name, exact: true });
  const login = 'setup-check';
  const sheet = sa.locator('app-security .sheet');
  await button(sa, '+ Create account').click();
  await sheet.locator('[name=name]').fill('Onboarding fixture');
  await sheet.locator('[name=id]').fill(login);
  await sheet.locator('[name=validity]').selectOption({ label: '6 hr' });
  await button(sheet, 'Create account').click();
  const secretField = sheet.locator('input[readonly]');
  const initial = await secretField.inputValue();
  assert.equal(initial.length, 20);
  assert.equal(await secretField.getAttribute('type'), 'password');
  const download = sa.waitForEvent('download');
  await button(sheet, 'Download PDF').click();
  const file = await download;
  assert.ok(
    fs
      .readFileSync(await file.path())
      .subarray(0, 4)
      .equals(Buffer.from('%PDF')),
  );
  await file.delete();
  await button(sheet, 'Done').click();
  console.log('Temporary credential generation and PDF passed');

  const guest = await browser.newPage();
  guest.setDefaultTimeout(7500);
  await guest.route('**/*', routeRequest);
  await guest.goto(origin + '/company-contexts');
  const signIn = async (password) => {
    await guest.fill('[name=loginId]', login);
    await guest.fill('[name=password]', password);
    const response = guest.waitForResponse((r) => r.url().endsWith('/auth/login'));
    await guest.press('[name=password]', 'Enter');
    assert.equal((await response).status(), 200);
  };
  await signIn(initial);
  await guest.locator('[name=newPassword]').waitFor();
  assert.equal(await guest.evaluate(() => sessionStorage.getItem('misa_token')), null);
  const personal = 'Temporary fixture: meadow and lake 7';
  await guest.fill('[name=newPassword]', personal);
  await guest.fill('[name=confirm]', personal);
  await button(guest, 'Set password').click();
  await guest.getByText(/Password saved/).waitFor();
  await signIn(personal);
  await guest.waitForFunction(() => !!sessionStorage.getItem('misa_token'));
  await sa.evaluate(() => window.dispatchEvent(new Event('focus')));
  const row = sa.locator('app-security tbody tr').filter({ hasText: login });
  await row.getByText('Established', { exact: true }).waitFor();
  console.log('First login, setup and status refresh passed');
  await button(sa, 'Review ' + login).click();
  await button(sheet, 'Password').click();
  await button(sheet, 'Reset password').click();
  await sheet.locator('[name=reason]').fill('Fixture recovery');
  await button(sheet, 'Confirm reset password').click();
  const replacement = await secretField.inputValue();
  assert.ok(replacement.length === 20 && replacement !== initial);
  assert.equal((await api(guest, '/auth/me')).status, 401);
  const pendingRow = (await api(sa, '/accounts/security?search=' + login)).data.items[0];
  assert.equal(pendingRow.status, 'Pending');
  await guest.reload();
  await signIn(replacement);
  await guest.locator('[name=newPassword]').waitFor();
  await guest.close();
  sa.once('dialog', (dialog) => dialog.accept());
  await button(sheet, 'Done').click();
  console.log('Password reset, session invalidation and replacement login passed');
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, headless: true });
  try {
    const pages = {},
      errors = [];
    for (const login of ['root', 'test2', 'test1', 'second']) {
      const page = (pages[login] = await browser.newPage({
        viewport: { width: 1360, height: 850 },
      }));
      page.setDefaultTimeout(14000);
      page.on('pageerror', (e) => errors.push(e.message));
      await page.route('**/*', routeRequest);
      await page.goto(origin + '/company-contexts');
      await page.fill('[name=loginId]', login);
      await page.fill('[name=password]', 'correct horse battery staple');
      await page.press('[name=password]', 'Enter');
      await page.waitForFunction(() => !!sessionStorage.getItem('misa_token'));
      const list = await api(page, '/company-contexts');
      assert.equal(list.status, 200);
      assert.equal(list.data.length, 1);
      assert.equal(list.data[0].name, 'Workspace ' + login);
      await page.goto(origin + '/admin');
      if (['test1', 'second'].includes(login)) {
        await page.waitForURL('**/profile');
        await page.getByText('My usage', { exact: true }).waitFor();
        assert.equal((await api(page, '/admin/keys')).status, 403);
      } else {
        await page.getByText('User management', { exact: true }).waitFor();
        const titles = await page.locator('app-admin-center nav.tabs button').allTextContents();
        assert.equal(titles.includes('Permissions'), login === 'root');
        assert.equal(titles.includes('API Keys'), login === 'root');
      }
      console.log(login, 'login, ownership, navigation passed');
    }
    const { root: sa, test2: a, test1: u, second: v } = pages;
    await checkCredentials(browser, sa);
    const other = (await api(v, '/company-contexts')).data[0].id;
    assert.equal((await api(u, '/company-contexts/' + other)).status, 404);
    const uid = (await api(a, '/auth/me')).data.id;
    assert.ok(uid);
    await sa.getByRole('button', { name: 'Permissions', exact: true }).click();
    await sa.locator('app-policy select').nth(1).selectOption({ value: uid });
    const allow = sa.locator('app-policy article').first().getByRole('button', { name: 'Allow' });
    await allow.press('Enter');
    await sa.getByRole('dialog').waitFor();
    await sa.keyboard.press('Escape');
    await sa.getByRole('dialog').waitFor({ state: 'hidden' });
    assert.ok(await allow.evaluate((el) => el === document.activeElement));
    await sa.setViewportSize({ width: 390, height: 830 });
    assert.ok(
      await sa.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
      'mobile overflow',
    );
    const company = sa.locator('app-policy details.module').filter({hasText:'Company Context'});
    await company.locator('summary').click();
    const offerings = company.locator('.subgroup').filter({hasText:'Offering'});
    await offerings.getByRole('button', {name:'Deny all'}).click();
    const review = sa.getByRole('dialog');
    await review.getByText(/4 changes/).waitFor();
    await review.locator('textarea').fill('Verify offering controls');
    await review.getByRole('button', {name:'Confirm'}).click();
    await review.waitFor({state:'hidden'});
    const actions = (await api(a, '/me/profile')).data.context_actions;
    assert.ok(!actions.some(key => key.startsWith('offering.')) && actions.includes('market.add'));
    console.log('Company Context subgroup permissions passed');
    const editor = sa.locator('app-policy');
    await editor.getByRole('button', {name:'Risk monitor'}).click();
    await editor.locator('summary').filter({hasText:'test2'}).waitFor();
    await editor.getByRole('button', {name:'History'}).click();
    const history = editor.locator('details.module').first();
    await history.locator('summary').click();
    await history.getByText('Offering Delete', {exact:false}).first().waitFor();
    await history.getByRole('button', {name:'Review restoration'}).click();
    await review.getByText(/Effective access changes for 1 of 1/).waitFor();
    await review.locator('textarea').fill('Restore previous controls');
    await review.getByRole('button', {name:'Confirm'}).click();
    await review.waitFor({state:'hidden'});
    assert.ok((await api(a, '/me/profile')).data.context_actions.includes('offering.delete'));
    console.log('Risk monitoring, effective preview and restoration passed');
    const payload = {
      role: 'ADMIN',
      account: uid,
      feature: 'admin.users',
      action: 'create',
      reason: 'Acceptance',
      expected: null,
      enabled: true,
    };
    assert.equal((await api(sa, '/admin/policy', 'PUT', payload)).status, 200);
    await a.evaluate(() => window.dispatchEvent(new Event('focus')));
    await a.getByText('+ Create account').waitFor();
    await a.reload();
    await a.getByText('+ Create account').click();
    await a.getByText(/An authorized issuer must provide/).waitFor();
    await a.fill('app-security [name=name]', 'New user');
    await a.fill('app-security [name=id]', 'newuser');
    await a.getByRole('button', { name: 'Create account', exact: true }).click();
    await a.getByText(/Account created. An authorized issuer/).waitFor();
    const waiting = await api(a, '/accounts/security?status=Awaiting%20issuance');
    assert.deepEqual(
      waiting.data.items.map((row) => row.login_id),
      ['newuser'],
    );
    console.log('Create-only onboarding passed');
    assert.equal(
      (await api(sa, '/admin/policy', 'PUT', { ...payload, expected: true, enabled: null })).status,
      200,
    );
    await a.evaluate(() => window.dispatchEvent(new Event('focus')));
    await a.getByText('+ Create account').waitFor({ state: 'hidden' });
    assert.equal(
      (
        await api(sa, '/admin/users/' + uid + '/role', 'POST', {
          role: 'USER',
          expected: 'ADMIN',
          reason: 'Acceptance',
        })
      ).status,
      200,
    );
    await a.reload();
    await a.locator('[name=loginId]').waitFor();
    await new Promise((done) => {
      const id = ++serial;
      pending.set(id, done);
      bridge.stdin.write(JSON.stringify({ id, expire_second: true }) + '\n');
    });
    await v.reload();
    await v.locator('[name=loginId]').waitFor();
    assert.equal(await v.evaluate(() => sessionStorage.getItem('misa_token')), null);
    console.log('Expired session cleared');
    assert.deepEqual(errors, []);
    console.log('Keyboard, narrow layout, refresh, revocation and role change passed');
  } finally {
    await browser.close();
  }
})()
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  })
  .finally(() => bridge.stdin.end());
