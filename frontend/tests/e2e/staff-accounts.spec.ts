import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-052 (FR-109–FR-112, FR-117): administrators manage staff accounts; the last active
// administrator is protected and moderators get the web-only staff panel.

type Role = 'customer' | 'provider' | 'moderator' | 'administrator';

interface Staff {
  id: string;
  display_name: string;
  email: string;
  phone: string;
  role: 'moderator' | 'administrator';
  status: 'active' | 'suspended' | 'banned';
  created_at: string;
  last_login_at: string | null;
  deactivated_at: string | null;
  last_active_administrator: boolean;
}

const ADMIN: Staff = {
  id: 'admin-1',
  display_name: 'Adify Admin',
  email: 'admin@example.com',
  phone: '+380501110901',
  role: 'administrator',
  status: 'active',
  created_at: '2026-12-01T10:00:00Z',
  last_login_at: '2026-12-04T09:00:00Z',
  deactivated_at: null,
  last_active_administrator: true,
};

const MODERATOR: Staff = {
  id: 'mod-1',
  display_name: 'Dana Moderator',
  email: 'dana@example.com',
  phone: '+380501110902',
  role: 'moderator',
  status: 'active',
  created_at: '2026-12-02T10:00:00Z',
  last_login_at: null,
  deactivated_at: null,
  last_active_administrator: false,
};

const account = (role: Role | null) => ({
  id: role === 'administrator' ? ADMIN.id : 'account-1',
  display_name: role === 'administrator' ? ADMIN.display_name : 'Test Account',
  email: `${role ?? 'guest'}@example.com`,
  phone: '+380671234567',
  role,
  status: 'active',
  email_verified: true,
  phone_verified: true,
});

function markLastAdministrator(accounts: Staff[]) {
  const active = accounts.filter(
    (item) => item.role === 'administrator' && item.status === 'active',
  );
  for (const item of accounts) {
    item.last_active_administrator = active.length === 1 && item.id === active[0].id;
  }
}

async function mockApi(page: Page, options: { role?: Role | null; accounts?: Staff[] } = {}) {
  const { role = 'administrator' } = options;
  const accounts = (options.accounts ?? [ADMIN, MODERATOR]).map((item) => ({ ...item }));
  const api = {
    accounts,
    created: [] as Record<string, unknown>[],
    deactivated: [] as string[],
    reactivated: [] as string[],
    resets: [] as string[],
    history: [] as object[],
  };

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const origin = (await request.headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': '*',
      'access-control-allow-methods': '*',
    };
    const method = request.method();
    if (method === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const path = new URL(request.url()).pathname;
    const error = (status: number, type: string, msg: string, loc = ['body']) =>
      route.fulfill({ status, headers, json: { detail: [{ loc, msg, type }] } });

    if (path.endsWith('/auth/refresh')) {
      if (!role) return route.fulfill({ status: 401, headers, json: { detail: [] } });
      return route.fulfill({
        status: 200,
        headers,
        json: {
          access_token: 'token',
          token_type: 'bearer',
          expires_in: 900,
          account: account(role),
        },
      });
    }
    if (path.endsWith('/api/v1/categories'))
      return route.fulfill({ status: 200, headers, json: [] });

    if (path.endsWith('/admin/staff/history') && role === 'administrator') {
      return route.fulfill({ status: 200, headers, json: api.history });
    }
    if (path.includes('/admin/staff') && role !== 'administrator') {
      return error(403, 'administrator_required', 'Only administrators can do this.', [
        'header',
        'Authorization',
      ]);
    }
    if (path.endsWith('/admin/staff') && method === 'GET') {
      markLastAdministrator(api.accounts);
      return route.fulfill({ status: 200, headers, json: api.accounts });
    }
    if (path.endsWith('/admin/staff') && method === 'POST') {
      const body = request.postDataJSON() as {
        display_name: string;
        email: string;
        phone: string;
        role: 'moderator' | 'administrator';
      };
      api.created.push(body);
      const created: Staff = {
        id: `staff-${api.accounts.length + 1}`,
        display_name: body.display_name,
        email: body.email,
        phone: body.phone,
        role: body.role,
        status: 'active',
        created_at: '2026-12-04T12:00:00Z',
        last_login_at: null,
        deactivated_at: null,
        last_active_administrator: false,
      };
      api.accounts.push(created);
      api.history.unshift({
        id: `change-${api.history.length + 1}`,
        action: 'staff_account.created',
        target_id: created.id,
        display_name: created.display_name,
        role: created.role,
        changed_by: ADMIN.display_name,
        changed_at: created.created_at,
      });
      return route.fulfill({ status: 201, headers, json: created });
    }

    const match = path.match(/\/admin\/staff\/([^/]+)\/(deactivate|reactivate|password-reset)$/);
    const target = match ? api.accounts.find((item) => item.id === match[1]) : undefined;
    if (match && !target)
      return error(404, 'staff_not_found', 'This staff account could not be found.');
    if (target && match?.[2] === 'deactivate') {
      if (target.last_active_administrator)
        return error(
          409,
          'last_active_administrator',
          'The last active administrator cannot be deactivated.',
        );
      target.status = 'suspended';
      target.deactivated_at = '2026-12-04T12:30:00Z';
      api.deactivated.push(target.id);
      api.history.unshift({
        id: `change-${api.history.length + 1}`,
        action: 'staff_account.deactivated',
        target_id: target.id,
        display_name: target.display_name,
        role: target.role,
        changed_by: ADMIN.display_name,
        changed_at: target.deactivated_at,
      });
      return route.fulfill({ status: 200, headers, json: target });
    }
    if (target && match?.[2] === 'reactivate') {
      target.status = 'active';
      target.deactivated_at = null;
      api.reactivated.push(target.id);
      api.history.unshift({
        id: `change-${api.history.length + 1}`,
        action: 'staff_account.reactivated',
        target_id: target.id,
        display_name: target.display_name,
        role: target.role,
        changed_by: ADMIN.display_name,
        changed_at: '2026-12-04T12:35:00Z',
      });
      return route.fulfill({ status: 200, headers, json: target });
    }
    if (target && match?.[2] === 'password-reset') {
      api.resets.push(target.id);
      api.history.unshift({
        id: `change-${api.history.length + 1}`,
        action: 'staff_account.password_reset_requested',
        target_id: target.id,
        display_name: target.display_name,
        role: target.role,
        changed_by: ADMIN.display_name,
        changed_at: '2026-12-04T12:40:00Z',
      });
      return route.fulfill({ status: 202, headers });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return api;
}

const card = (page: Page, name: string) =>
  page.getByRole('listitem').filter({ has: page.getByRole('heading', { name, exact: true }) });

test('the administrator creates a moderator and sees it in the list', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/staff');

  await expect(page.getByRole('link', { name: 'Staff accounts' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await page.getByLabel('Display name').fill('Nadia Moderator');
  await page.getByLabel('Email address').fill('nadia@example.com');
  await page.getByLabel('Phone number').fill('+380501110903');
  await page.getByLabel('Initial password').fill('secret123');
  await page.getByRole('button', { name: 'Create staff account' }).click();

  const notice = page.locator('.staff-page-notice');
  await expect(notice).toContainText('Created moderator Nadia Moderator.');
  await expect(notice).toBeFocused();
  expect(api.created).toEqual([
    {
      display_name: 'Nadia Moderator',
      email: 'nadia@example.com',
      phone: '+380501110903',
      role: 'moderator',
      password: 'secret123',
    },
  ]);
  await expect(card(page, 'Nadia Moderator')).toContainText('Active');
  await expect(page.getByLabel('Display name')).toHaveValue('');
});

test('the administrator deactivates a moderator and blocks them, then reactivates', async ({
  page,
}) => {
  const api = await mockApi(page);
  await page.goto('/admin/staff');

  await page.getByRole('button', { name: 'Deactivate Dana Moderator' }).click();
  await expect(page.locator('.staff-page-notice')).toContainText('Dana Moderator is deactivated.');
  await expect(card(page, 'Dana Moderator')).toContainText('Deactivated');
  await expect(
    page.getByRole('button', { name: 'Send password reset to Dana Moderator' }),
  ).toHaveCount(0);
  expect(api.deactivated).toEqual(['mod-1']);

  await page.getByRole('button', { name: 'Reactivate Dana Moderator' }).click();
  await expect(page.locator('.staff-page-notice')).toContainText(
    'Dana Moderator can sign in again.',
  );
  await expect(card(page, 'Dana Moderator')).toContainText('Active');
  expect(api.reactivated).toEqual(['mod-1']);
});

test('the last active administrator cannot be deactivated', async ({ page }) => {
  const api = await mockApi(page, { accounts: [{ ...ADMIN }] });
  await page.goto('/admin/staff');

  await expect(page.getByRole('button', { name: 'Deactivate Adify Admin' })).toBeDisabled();
  await expect(
    page.getByText('This is the last active administrator, so it cannot be deactivated.'),
  ).toBeVisible();
  expect(api.deactivated).toEqual([]);
});

test('the administrator emails a password reset link', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/staff');

  await page.getByRole('button', { name: 'Send password reset to Dana Moderator' }).click();

  await expect(page.locator('.staff-page-notice')).toContainText(
    'A password reset link was emailed to dana@example.com.',
  );
  expect(api.resets).toEqual(['mod-1']);
  await expect(page.locator('.staff-history tbody tr').first()).toContainText(
    'Password reset sent',
  );
});

test('a moderator sees the moderation panel, not administration', async ({ page }) => {
  await mockApi(page, { role: 'moderator' });
  await page.goto('/staff');

  await expect(page.getByRole('heading', { name: 'Moderation panel' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Moderation panel' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await expect(page.getByRole('heading', { name: 'Administration' })).toHaveCount(0);
  await expect(page.getByText('web-only')).toBeVisible();
});

test('an administrator sees the administration links in the staff panel', async ({ page }) => {
  await mockApi(page, { role: 'administrator' });
  await page.goto('/staff');

  await expect(page.getByRole('heading', { name: 'Moderation panel' })).toBeVisible();
  await expect(page.locator('.staff-admin-card[href="/admin/staff"]')).toBeVisible();
  await expect(page.locator('.staff-admin-card[href="/admin/settings"]')).toBeVisible();
});

test('a customer is refused the staff panel and staff accounts', async ({ page }) => {
  await mockApi(page, { role: 'customer' });
  await page.goto('/staff');
  await expect(page.getByRole('heading', { name: 'Staff only' })).toBeVisible();

  await page.goto('/admin/staff');
  await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
});

test('a guest is asked to sign in', async ({ page }) => {
  await mockApi(page, { role: null });
  await page.goto('/admin/staff');

  await expect(
    page.getByText('Sign in as an administrator to manage staff accounts.'),
  ).toBeVisible();
  await expect(page.locator('main').getByRole('link', { name: 'Sign in' })).toBeVisible();
});

test('the staff pages have no accessibility violations', async ({ page }) => {
  await mockApi(page);
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/admin/staff');
    await page.getByLabel('Display name').fill('Nadia Moderator');
    await page.getByRole('button', { name: 'Create staff account' }).click();
    await expect(page.getByText('Enter a valid email address.')).toBeVisible();

    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
    expect(results.violations).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  }
});
