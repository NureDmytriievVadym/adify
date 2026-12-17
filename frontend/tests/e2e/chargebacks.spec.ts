import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-033 (FR-099): an administrator records a monobank chargeback for a charged order, which
// freezes its funds and holds its payout, and resolves it to unfreeze them. Audited.
const ORDER_ID = '5b0c7d1e-2f3a-4b5c-8d6e-7f8091a2b3c4';
const ADMIN = 'Adify Admin';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

type Role = 'customer' | 'provider' | 'moderator' | 'administrator';

const orderSummary = (payout_status: string | null) => ({
  id: ORDER_ID,
  listing_title: 'Your brand on a design journal',
  customer: customer.display_name,
  provider: provider.display_name,
  status: 'done',
  price_uah: '3000.00',
  payout_status,
});

// The preview runs without the API; this mock answers like the chargeback endpoints.
async function mockApi(page: Page, role: Role = 'administrator', frozen = false) {
  const me = {
    id: role === 'customer' ? customer.id : role === 'provider' ? provider.id : 'admin-1',
    display_name: role === 'administrator' ? ADMIN : 'Test Account',
    email: `${role}@example.com`,
    phone: '+380671234567',
    role,
    status: 'active',
    email_verified: true,
    phone_verified: true,
  };
  const api = { opened: [] as string[], resolved: [] as string[] };
  const chargebacks: Record<string, unknown>[] = [];
  const order = {
    id: ORDER_ID,
    status: 'done',
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    payment_context: 'initial',
    payment_return_status: null,
    additional_amount_due: null,
    commission_percent: '10.00',
    platform_fee_uah: '300.00',
    provider_payout_uah: '2700.00',
    deadline: null,
    stages: [],
    evidence: [],
    creatives: [],
    creative_upload_allowed: false,
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    requirements: {
      listing_type: 'offer',
      category: 'website-banners',
      has_requirements: false,
      specs: [],
      requires_creatives: false,
    },
    listing: { id: 'listing', title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: role === 'provider',
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    paid_at: '2026-12-01T10:06:00Z',
    start_deadline: null,
    work_started_at: '2026-12-02T09:00:00Z',
    work_start_blocker: null,
    canceled_at: null,
    cancel_reason: null,
    review_started_at: '2026-12-03T15:00:00Z',
    completed_at: '2026-12-04T12:00:00Z',
    payout:
      role === 'provider'
        ? {
            status: frozen ? 'frozen' : 'scheduled',
            amount_uah: '2700.00',
            platform_fee_uah: '300.00',
            commission_percent: '10.00',
            iban: 'UA57 •••• 6001',
            scheduled_for: frozen ? null : '2026-12-08',
            created_at: '2026-12-04T12:00:00Z',
          }
        : null,
    funds_frozen: frozen,
    change_requests: [],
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
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const path = new URL(request.url()).pathname;
    const isOpen = chargebacks.some((c) => c.status === 'open');
    if (path.endsWith('/auth/refresh')) {
      return route.fulfill({
        status: 200,
        headers,
        json: { access_token: 'token', token_type: 'bearer', expires_in: 900, account: me },
      });
    }
    if (path === `/api/v1/orders/${ORDER_ID}`) {
      return route.fulfill({ status: 200, headers, json: order });
    }
    if (role !== 'administrator' && path.startsWith('/api/v1/admin/')) {
      return route.fulfill({
        status: 403,
        headers,
        json: { detail: [{ loc: [], msg: 'Only administrators can do this.' }] },
      });
    }
    if (path === '/api/v1/admin/chargebacks') {
      return route.fulfill({ status: 200, headers, json: chargebacks });
    }
    if (path === '/api/v1/admin/chargebacks/orders') {
      const orders = isOpen
        ? []
        : [
            {
              ...orderSummary('scheduled'),
              charged_uah: '3000.00',
              work_started_at: '2026-12-02T09:00:00Z',
            },
          ];
      return route.fulfill({ status: 200, headers, json: orders });
    }
    if (path === `/api/v1/admin/orders/${ORDER_ID}/chargebacks`) {
      const { reason } = request.postDataJSON() as { reason: string };
      api.opened.push(reason);
      const chargeback = {
        id: 'cb-1',
        order: orderSummary('frozen'),
        amount_uah: '3000.00',
        reason,
        status: 'open',
        opened_by: ADMIN,
        opened_at: '2026-12-06T10:00:00Z',
        resolved_by: null,
        resolved_at: null,
        resolution_note: null,
        audit: [
          {
            action: 'chargeback.opened',
            actor: ADMIN,
            details: { order_id: ORDER_ID, amount: '3000.00', reason },
            created_at: '2026-12-06T10:00:00Z',
          },
        ],
      };
      chargebacks.unshift(chargeback);
      return route.fulfill({ status: 201, headers, json: chargeback });
    }
    if (path === '/api/v1/admin/chargebacks/cb-1/resolve') {
      const { note } = request.postDataJSON() as { note: string };
      api.resolved.push(note);
      const chargeback = chargebacks[0] as Record<string, unknown> & { audit: object[] };
      Object.assign(chargeback, {
        status: 'resolved',
        order: orderSummary('scheduled'),
        resolved_by: ADMIN,
        resolved_at: '2026-12-06T11:00:00Z',
        resolution_note: note,
      });
      chargeback.audit.push({
        action: 'chargeback.resolved',
        actor: ADMIN,
        details: { order_id: ORDER_ID, note },
        created_at: '2026-12-06T11:00:00Z',
      });
      return route.fulfill({ status: 200, headers, json: chargeback });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return api;
}

test('the administrator freezes and then unfreezes an order with a chargeback', async ({
  page,
}) => {
  const api = await mockApi(page);
  await page.goto('/admin/chargebacks');

  await expect(page.getByText('No chargebacks yet.')).toBeVisible();
  await page.getByRole('button', { name: 'Record chargeback' }).click();
  await expect(page.locator('.field-error')).toHaveText('Enter the reason monobank reported.');
  expect(api.opened).toEqual([]);

  await page.getByLabel('Reason monobank reported').fill('Cardholder does not recognise it');
  await page.getByRole('button', { name: 'Record chargeback' }).click();

  await expect(page.getByRole('status')).toContainText('The funds are frozen');
  const card = page.locator('.chargeback-list li').first();
  await expect(card).toContainText('Funds frozen');
  await expect(card).toContainText('Payout frozen');
  await expect(card).toContainText('Chargeback recorded, funds frozen');
  await expect(page.getByText('No charged orders.')).toBeVisible();
  let audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  await page.getByLabel('How monobank resolved it').fill('Merchant won the case');
  await page.getByRole('button', { name: 'Mark resolved' }).click();

  await expect(page.getByRole('status')).toContainText('The funds are unfrozen');
  await expect(card).toContainText('Resolved');
  await expect(card).toContainText('Payout scheduled');
  await expect(card).toContainText('Merchant won the case');
  await expect(card.locator('tbody tr')).toHaveCount(2);
  await expect(card).toContainText('Chargeback resolved, funds unfrozen');
  expect(api.opened).toEqual(['Cardholder does not recognise it']);
  expect(api.resolved).toEqual(['Merchant won the case']);
  audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('only an administrator handles chargebacks', async ({ page }) => {
  await mockApi(page, 'moderator');
  await page.goto('/admin/chargebacks');

  await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Record chargeback' })).toHaveCount(0);
});

test('the provider sees the frozen funds and the payout on hold', async ({ page }) => {
  await mockApi(page, 'provider', true);
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByText('A chargeback for this payment is open at monobank.')).toBeVisible();
  await expect(page.locator('.payout-details')).toContainText('On hold: chargeback open');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('the customer sees the frozen funds too', async ({ page }) => {
  await mockApi(page, 'customer', true);
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByText('A chargeback for this payment is open at monobank.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Payout' })).toHaveCount(0);
});
