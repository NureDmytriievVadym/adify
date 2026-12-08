import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-038 (FR-067, FR-068, FR-104): moderators warn, suspend, or ban an account; the user
// sees a warning on their account page and a suspended or banned user cannot sign in.

type Role = 'customer' | 'provider' | 'moderator' | 'administrator';
type Status = 'active' | 'suspended' | 'banned';

const ME = { id: 'me', display_name: 'Dana Moderator' };
const TARGET_ID = 'acc-1';

interface Options {
  role?: Role;
  // The moderator who set the current suspension or ban, when it is not this moderator.
  imposedBy?: string;
}

// The preview runs without the API; this mock answers like the moderation endpoints.
async function mockApi(page: Page, { role = 'moderator', imposedBy }: Options = {}) {
  const me = {
    id: role === 'moderator' || role === 'administrator' ? ME.id : TARGET_ID,
    display_name: role === 'provider' ? 'Digital Daily' : ME.display_name,
    email: `${role}@example.com`,
    phone: '+380671234567',
    role,
    status: 'active',
    email_verified: true,
    phone_verified: true,
  };
  const target = {
    id: TARGET_ID,
    display_name: 'Digital Daily',
    email: 'digital.daily@example.com',
    phone: '+380672222222',
    role: 'provider',
    status: 'active' as Status,
    suspended_until: null as string | null,
    created_at: '2026-11-20T10:00:00Z',
    history: [] as object[],
  };
  let lastImposer = imposedBy ?? ME.display_name;
  const calls: { action: string; reason: string }[] = [];

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const origin = (await request.headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': '*',
      'access-control-allow-methods': '*',
    };
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const path = new URL(request.url()).pathname;
    const error = (status: number, type: string, msg: string) =>
      route.fulfill({ status, headers, json: { detail: [{ loc: ['body'], msg, type }] } });

    if (path.endsWith('/auth/refresh')) {
      return route.fulfill({
        status: 200,
        headers,
        json: { access_token: 'token', token_type: 'bearer', expires_in: 900, account: me },
      });
    }
    if (path.endsWith('/accounts/me/verification')) {
      return route.fulfill({ status: 200, headers, json: {} });
    }
    if (path.endsWith('/accounts/me/warnings')) {
      return route.fulfill({
        status: 200,
        headers,
        json: [
          {
            id: 'w-1',
            reason: 'Your listing photos do not match the placement.',
            created_at: '2026-12-07T09:30:00Z',
          },
        ],
      });
    }
    if (
      path.startsWith('/api/v1/moderation/') &&
      role !== 'moderator' &&
      role !== 'administrator'
    ) {
      return error(403, 'moderation_required', 'Only moderators and administrators can do this.');
    }
    if (path === '/api/v1/moderation/accounts') {
      return route.fulfill({ status: 200, headers, json: [{ ...target, history: undefined }] });
    }
    if (path === `/api/v1/moderation/accounts/${TARGET_ID}`) {
      return route.fulfill({ status: 200, headers, json: target });
    }
    const action = path.match(/\/moderation\/accounts\/acc-1\/(\w+)$/)?.[1];
    if (action) {
      const { reason } = request.postDataJSON() as { reason: string };
      calls.push({ action, reason });
      const kind = {
        warn: 'warning',
        suspend: 'suspension',
        ban: 'ban',
        reinstate: 'reinstatement',
      }[action];
      if (action === 'reinstate' && lastImposer === ME.display_name) {
        return error(
          403,
          'different_moderator_required',
          'Another moderator or an administrator reviews this appeal, not the moderator who imposed it.',
        );
      }
      if (action === 'suspend') {
        target.status = 'suspended';
        target.suspended_until = '2026-12-15T10:00:00Z';
      } else if (action === 'ban') {
        target.status = 'banned';
        target.suspended_until = null;
      } else if (action === 'reinstate') {
        target.status = 'active';
        target.suspended_until = null;
      }
      if (action === 'suspend' || action === 'ban') lastImposer = ME.display_name;
      target.history.unshift({
        id: `s-${target.history.length + 1}`,
        kind,
        reason,
        ends_at: action === 'suspend' ? target.suspended_until : null,
        created_by: ME.display_name,
        created_at: '2026-12-08T10:00:00Z',
      });
      return route.fulfill({ status: 200, headers, json: target });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return { calls, target };
}

async function openTarget(page: Page) {
  await page.goto('/staff/accounts');
  await page.getByRole('button', { name: /Digital Daily/ }).click();
  await expect(page.getByRole('heading', { name: 'Digital Daily' })).toBeFocused();
}

test('a moderator warns and then suspends an account', async ({ page }) => {
  const { calls } = await mockApi(page);
  await openTarget(page);

  await page.getByRole('button', { name: 'Warn' }).click();
  await expect(page.locator('#sanction-reason-error')).toHaveText(
    'Enter the reason for this step.',
  );
  expect(calls).toEqual([]);

  await page.getByLabel('Reason').fill('Misleading listing photos');
  await page.getByRole('button', { name: 'Warn' }).click();
  await expect(page.getByRole('status')).toContainText('Digital Daily is warned.');
  await expect(page.locator('tbody tr').first()).toContainText('Misleading listing photos');

  await page.getByLabel('Reason').fill('Repeated misleading listings');
  await page.getByRole('button', { name: 'Suspend' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Suspend Digital Daily?');
  await dialog.getByRole('button', { name: 'Suspend' }).click();

  await expect(page.getByRole('status')).toContainText('Digital Daily is suspended.');
  await expect(page.locator('.staff-card .staff-badge')).toHaveText('Suspended');
  await expect(page.getByText('Suspended until')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Lift the suspension' })).toBeVisible();
  expect(calls.map((c) => c.action)).toEqual(['warn', 'suspend']);
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a ban is confirmed and cannot be lifted by the same moderator', async ({ page }) => {
  const { calls } = await mockApi(page);
  await openTarget(page);

  await page.getByLabel('Reason').fill('Fraudulent payments');
  await page.getByRole('button', { name: 'Ban permanently' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Ban permanently' }).click();
  await expect(page.locator('.staff-card .staff-badge')).toHaveText('Banned');

  await page.getByLabel('Reason').fill('Appeal upheld');
  await page.getByRole('button', { name: 'Lift the ban' }).click();

  await expect(page.getByRole('alert')).toContainText('Another moderator or an administrator');
  await expect(page.locator('.staff-card .staff-badge')).toHaveText('Banned');
  expect(calls.map((c) => c.action)).toEqual(['ban', 'reinstate']);
});

test('another moderator lifts the ban after an appeal', async ({ page }) => {
  const { target } = await mockApi(page, { imposedBy: 'Other Moderator' });
  target.status = 'banned';
  await openTarget(page);

  await page.getByLabel('Reason').fill('Appeal upheld by email');
  await page.getByRole('button', { name: 'Lift the ban' }).click();

  await expect(page.getByRole('status')).toContainText('is reinstated');
  await expect(page.locator('.staff-card .staff-badge')).toHaveText('Active');
});

test('the warned user sees the warning on their account page', async ({ page }) => {
  await mockApi(page, { role: 'provider' });
  await page.goto('/account');

  const warnings = page.getByRole('region', { name: 'A warning from moderators' });
  await expect(warnings).toContainText('Your listing photos do not match the placement.');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('customers and providers cannot moderate accounts', async ({ page }) => {
  await mockApi(page, { role: 'customer' });
  await page.goto('/staff/accounts');

  await expect(page.getByRole('heading', { name: 'Moderators only' })).toBeVisible();
});

test('a suspended user is told until when at sign-in', async ({ page }) => {
  await page.route('**/api/v1/auth/*', async (route) => {
    const origin = (await route.request().headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'content-type',
      'access-control-allow-methods': 'POST',
    };
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    if (route.request().url().endsWith('/sign-in')) {
      return route.fulfill({
        status: 403,
        headers,
        json: {
          detail: [
            {
              loc: ['body'],
              msg: 'This account is suspended until 15 December 2026, 12:00 Kyiv time.',
              type: 'account_suspended',
            },
          ],
        },
      });
    }
    return route.fulfill({ status: 401, headers, json: { detail: [] } });
  });
  await page.goto('/sign-in');

  await page.getByLabel('Email address').fill('digital.daily@example.com');
  await page.getByLabel('Password').fill('secret123');
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page.getByRole('alert')).toHaveText(
    'This account is suspended until 15 December 2026, 12:00 Kyiv time.',
  );
});
