import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-039 (FR-070, FR-103, FR-116): moderator and administrator actions are audited, and
// only an administrator can open the log.

type Role = 'administrator' | 'moderator' | 'customer' | 'provider';

interface Entry {
  id: string;
  actor: { id: string; display_name: string; role: Role };
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

const account = (role: Role) => ({
  id: role === 'administrator' ? 'admin-1' : 'moderator-1',
  display_name: role === 'administrator' ? 'Adify Administrator' : 'Demo Moderator',
  email: `${role}@example.com`,
  phone: '+380671234567',
  role,
  status: 'active',
  email_verified: true,
  phone_verified: true,
});

const entries: Entry[] = [
  {
    id: 'audit-1',
    actor: { id: 'moderator-1', display_name: 'Demo Moderator', role: 'moderator' },
    action: 'moderation.review_removed',
    target_type: 'review',
    target_id: 'review-1',
    details: { old: 'published', new: 'removed', rating: 2 },
    created_at: '2026-12-03T10:00:00Z',
  },
  {
    id: 'audit-2',
    actor: { id: 'moderator-1', display_name: 'Demo Moderator', role: 'moderator' },
    action: 'moderation.report_status_changed',
    target_type: 'moderation_report',
    target_id: 'report-1',
    details: { old: 'in_review', new: 'dismissed', reason: 'No rule was broken.' },
    created_at: '2026-12-03T09:30:00Z',
  },
  {
    id: 'audit-3',
    actor: { id: 'admin-1', display_name: 'Adify Administrator', role: 'administrator' },
    action: 'platform_setting.changed',
    target_type: 'platform_setting',
    target_id: 'commission_percent',
    details: { old: '10.00', new: '12.50' },
    created_at: '2026-12-02T16:00:00Z',
  },
  {
    id: 'audit-4',
    actor: { id: 'admin-1', display_name: 'Adify Administrator', role: 'administrator' },
    action: 'moderation.listing_removed',
    target_type: 'listing',
    target_id: 'listing-1',
    details: { old: 'active', new: 'removed', title: 'Your brand on a design journal' },
    created_at: '2026-12-02T12:00:00Z',
  },
];

async function mockApi(page: Page, options: { role?: Role | null; records?: Entry[] } = {}) {
  const { role = 'administrator', records = entries } = options;
  const api = { filters: [] as URLSearchParams[] };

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
    const url = new URL(request.url());
    const path = url.pathname;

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
    if (path.endsWith('/categories')) return route.fulfill({ status: 200, headers, json: [] });
    if (path.endsWith('/admin/audit-log')) {
      if (role !== 'administrator') {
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
      }
      api.filters.push(url.searchParams);
      const target = url.searchParams.get('target_type');
      const matching = target ? records.filter((entry) => entry.target_type === target) : records;
      const offset = Number(url.searchParams.get('offset') ?? 0);
      const limit = Number(url.searchParams.get('limit') ?? 50);
      return route.fulfill({
        status: 200,
        headers,
        json: { items: matching.slice(offset, offset + limit), total: matching.length },
      });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return api;
}

test('the administrator sees who did what, to which target, and when', async ({ page }) => {
  await mockApi(page);
  await page.goto('/admin/audit');

  await expect(page.getByRole('link', { name: 'Audit log', exact: true }).first()).toHaveAttribute(
    'aria-current',
    'page',
  );
  await expect(page.getByRole('heading', { name: 'Audit log' })).toBeVisible();

  const rows = page.locator('.audit-card tbody tr');
  await expect(rows).toHaveCount(4);
  const removal = rows.filter({ hasText: 'Removed a review' });
  await expect(removal).toContainText('Demo Moderator');
  await expect(removal).toContainText('Review');
  await expect(removal).toContainText('published → removed');

  const setting = rows.filter({ hasText: 'Changed a platform setting' });
  await expect(setting).toContainText('commission_percent');
  await expect(setting).toContainText('10.00 → 12.50');
  await expect(setting).toContainText('Adify Administrator');

  const decision = rows.filter({ hasText: 'Updated a report' });
  await expect(decision).toContainText('in_review → dismissed');
  await expect(decision).toContainText('reason: No rule was broken.');

  await page.getByLabel('Target').selectOption('listing');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('Removed a listing');
});

test('a moderator is refused the audit log in the API and on the page', async ({ page }) => {
  const api = await mockApi(page, { role: 'moderator' });
  await page.goto('/admin/audit');

  await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Audit log' })).toBeVisible();
  await expect(page.locator('.audit-card')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Audit log', exact: true })).toHaveCount(0);
  expect(api.filters).toEqual([]);
});

test('an administrator can page through sanctions and filter dispute decisions', async ({
  page,
}) => {
  const accountActions: Entry[] = Array.from({ length: 51 }, (_, index) => ({
    ...entries[0],
    id: `sanction-${index}`,
    action: 'account.warned',
    target_type: 'account',
    target_id: `account-${index}`,
    details: { reason: 'Repeated violations', status: 'active' },
  }));
  await mockApi(page, {
    records: [
      ...accountActions,
      {
        ...entries[0],
        id: 'dispute-1',
        action: 'dispute.resolved',
        target_type: 'order',
        target_id: 'order-1',
        details: { outcome: 'full_refund' },
      },
    ],
  });
  await page.goto('/admin/audit');

  const rows = page.locator('.audit-card tbody tr');
  await page.getByLabel('Target').selectOption('account');
  await expect(rows).toHaveCount(50);
  await page.getByRole('button', { name: 'Next' }).click();
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('account-50');
  await expect(rows.first()).toContainText('Warned an account');
  await page.getByRole('button', { name: 'Previous' }).click();
  await expect(rows).toHaveCount(50);

  await page.getByLabel('Target').selectOption('order');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('Resolved a dispute');
});

test('the audit log has no accessibility violations', async ({ page }) => {
  await mockApi(page);
  await page.goto('/admin/audit');
  await expect(page.locator('.audit-card tbody tr')).toHaveCount(4);

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});
