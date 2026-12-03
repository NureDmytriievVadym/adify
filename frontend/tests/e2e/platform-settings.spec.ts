import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-053 (FR-113, FR-116): administrators change platform settings; each change is logged.

type Role = 'customer' | 'provider' | 'moderator' | 'administrator';

const spec = (
  key: string,
  group: string,
  label: string,
  unit: string,
  value: string,
  minimum: string,
  maximum: string,
  extra: { decimal_places?: number; limit_note?: string } = {},
) => ({
  key,
  group,
  label,
  description: `${label} description.`,
  unit,
  value,
  default: value,
  minimum,
  maximum,
  decimal_places: extra.decimal_places ?? 0,
  limit_note: extra.limit_note ?? '',
  updated_at: null as string | null,
});

const SETTINGS = () => [
  spec('commission_percent', 'Payments', 'Platform commission', '%', '10.00', '0', '30', {
    decimal_places: 2,
  }),
  spec(
    'unpaid_order_timeout_days',
    'Order timeouts',
    'Unpaid-order timeout',
    'days',
    '30',
    '1',
    '90',
  ),
  spec(
    'paid_order_start_timeout_days',
    'Order timeouts',
    'Paid-order start timeout',
    'days',
    '7',
    '1',
    '8',
    { limit_note: 'Mono cancels an unfinalized hold after 9 days.' },
  ),
  spec('review_auto_complete_days', 'Order timeouts', 'Auto-completion', 'days', '14', '1', '60'),
  spec(
    'counter_evidence_business_days',
    'Disputes',
    'Counter-evidence period',
    'business days',
    '3',
    '1',
    '15',
  ),
  spec('suspension_days', 'Moderation', 'Suspension duration', 'days', '7', '1', '365'),
  spec('max_listing_attachments', 'Attachments', 'Files per listing', 'files', '5', '1', '20'),
  spec('max_attachment_size_mb', 'Attachments', 'File size limit', 'MB', '10', '1', '50'),
];

async function mockApi(page: Page, role: Role | null = 'administrator') {
  const settings = SETTINGS();
  const history: object[] = [];
  const patches: Record<string, string>[] = [];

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

    if (path.endsWith('/auth/refresh')) {
      if (!role) return route.fulfill({ status: 401, headers, json: { detail: [] } });
      return route.fulfill({
        status: 200,
        headers,
        json: {
          access_token: 'token',
          token_type: 'bearer',
          expires_in: 900,
          account: {
            id: '9',
            display_name: 'Adify Admin',
            email: 'admin@example.com',
            phone: '+380501110901',
            role,
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path.endsWith('/admin/settings/history')) {
      return route.fulfill({ status: 200, headers, json: history });
    }
    if (path.endsWith('/admin/settings') && method === 'PATCH') {
      const body = request.postDataJSON() as Record<string, string>;
      patches.push(body);
      const problems = Object.entries(body)
        .filter(([key, value]) => {
          const setting = settings.find((item) => item.key === key)!;
          return Number(value) > Number(setting.maximum);
        })
        .map(([key]) => ({ loc: ['body', key], msg: 'Rejected by the API.', type: 'range' }));
      if (problems.length)
        return route.fulfill({ status: 422, headers, json: { detail: problems } });
      for (const [key, value] of Object.entries(body)) {
        const setting = settings.find((item) => item.key === key)!;
        history.unshift({
          id: `change-${history.length}`,
          key,
          label: setting.label,
          unit: setting.unit,
          old_value: setting.value,
          new_value: setting.decimal_places ? Number(value).toFixed(2) : value,
          changed_by: { id: '9', display_name: 'Adify Admin' },
          changed_at: '2026-12-03T12:15:00Z',
        });
        setting.value = setting.decimal_places ? Number(value).toFixed(2) : value;
        setting.updated_at = '2026-12-03T12:15:00Z';
      }
      return route.fulfill({ status: 200, headers, json: { settings } });
    }
    if (path.endsWith('/admin/settings')) {
      if (role !== 'administrator')
        return route.fulfill({
          status: 403,
          headers,
          json: {
            detail: [
              {
                loc: ['header', 'Authorization'],
                msg: 'Only administrators can do this.',
                type: 'administrator_required',
              },
            ],
          },
        });
      return route.fulfill({ status: 200, headers, json: { settings } });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return patches;
}

const settingsPage = '/admin/settings';

test('the administrator changes the commission and sees it in the history', async ({ page }) => {
  const patches = await mockApi(page);
  await page.goto(settingsPage);

  await expect(page.getByRole('link', { name: 'Platform settings' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  const commission = page.getByLabel('Platform commission');
  await expect(commission).toHaveValue('10');
  await expect(
    page.getByText('No changes yet. Every setting still has its default.'),
  ).toBeVisible();
  await commission.fill('12');
  await page.getByRole('button', { name: 'Save changes' }).click();

  const notice = page.locator('.settings-notice');
  await expect(notice).toContainText('Platform commission: 10% → 12%');
  await expect(notice).toBeFocused();
  expect(patches).toEqual([{ commission_percent: '12' }]);
  const row = page.locator('.settings-history tbody tr').first();
  await expect(row).toContainText('Platform commission');
  await expect(row).toContainText('10% → 12%');
  await expect(row).toContainText('Adify Admin');
});

test('out-of-range values are explained and nothing is sent', async ({ page }) => {
  const patches = await mockApi(page);
  await page.goto(settingsPage);

  await page.getByLabel('Platform commission').fill('35');
  await page.getByLabel('Paid-order start timeout').fill('9');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByText('Use 0 to 30%.')).toBeVisible();
  await expect(
    page.getByText('Use 1 to 8 days. Mono cancels an unfinalized hold after 9 days.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByLabel('Platform commission')).toBeFocused();
  await expect(page.getByLabel('Platform commission')).toHaveAttribute('aria-invalid', 'true');
  expect(patches).toEqual([]);
});

test('whole numbers and decimal places are checked before saving', async ({ page }) => {
  const patches = await mockApi(page);
  await page.goto(settingsPage);

  await page.getByLabel('Files per listing').fill('2.5');
  await page.getByLabel('Platform commission').fill('12.345');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByText('Use a whole number.')).toBeVisible();
  await expect(page.getByText('Use at most 2 decimal places.')).toBeVisible();
  expect(patches).toEqual([]);
});

test('saving unchanged values sends nothing', async ({ page }) => {
  const patches = await mockApi(page);
  await page.goto(settingsPage);

  await page.getByLabel('Platform commission').fill('10.0');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByText('Nothing to save: every value is unchanged.')).toBeVisible();
  expect(patches).toEqual([]);
});

test('errors from the API are shown next to their setting', async ({ page }) => {
  await mockApi(page);
  await page.goto(settingsPage);
  // The client allows 90 days; this mock API pretends a stricter rule.
  await page.route('**/api/v1/admin/settings', async (route) => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    const origin = (await route.request().headerValue('origin')) ?? '*';
    return route.fulfill({
      status: 422,
      headers: {
        'access-control-allow-origin': origin,
        'access-control-allow-credentials': 'true',
      },
      json: {
        detail: [
          {
            loc: ['body', 'unpaid_order_timeout_days'],
            msg: 'Use 1 to 60 days.',
            type: 'setting_out_of_range',
          },
        ],
      },
    });
  });

  await page.getByLabel('Unpaid-order timeout').fill('90');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByText('Use 1 to 60 days.')).toBeVisible();
  await expect(page.getByLabel('Unpaid-order timeout')).toBeFocused();
});

test('moderators and marketplace users are told the page is for administrators', async ({
  page,
}) => {
  for (const role of ['moderator', 'provider'] as const) {
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await mockApi(page, role);
    await page.goto(settingsPage);

    await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
    await expect(page.getByLabel('Platform commission')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Platform settings' })).toHaveCount(0);
  }
});

test('guests are asked to sign in', async ({ page }) => {
  await mockApi(page, null);
  await page.goto(settingsPage);

  await expect(
    page.getByText('Sign in as an administrator to manage the platform settings.'),
  ).toBeVisible();
});

test('the settings page has no accessibility violations', async ({ page }) => {
  await mockApi(page);
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(settingsPage);
    await page.getByLabel('Platform commission').fill('35');
    await page.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('Use 0 to 30%.')).toBeVisible();

    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
    expect(results.violations).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  }
});
