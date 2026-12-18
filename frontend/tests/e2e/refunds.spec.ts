import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '3d7c2a51-6b0e-4c8f-9a1d-5e2f7b9c0a41';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

interface Refund {
  kind: 'hold_release' | 'charge_refund';
  status: 'pending' | 'succeeded' | 'failed';
  reason: 'order_ended' | 'late_payment' | 'dispute_refund';
  failure_reason?: string;
}

interface Options {
  viewer?: 'customer' | 'provider';
  status: 'canceled' | 'done';
  refund: Refund;
}

// The preview runs without the API; this mock serves an order with one refund (ADY-029).
async function mockApi(page: Page, { viewer = 'customer', status, refund }: Options) {
  const me = viewer === 'customer' ? customer : provider;
  const disputed = refund.reason === 'dispute_refund';
  const state = { refund: { ...refund } };
  const order = () => ({
    id: ORDER_ID,
    status,
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    commission_percent: '10.00',
    platform_fee_uah: disputed ? '0.00' : '300.00',
    provider_payout_uah: disputed ? '0.00' : '2700.00',
    deadline: null,
    stages: [],
    evidence: [],
    change_requests: [],
    creatives: [],
    creative_replacements: [],
    creative_upload_allowed: false,
    requirements: {
      listing_type: 'offer',
      category: 'sponsored-articles',
      has_requirements: false,
      specs: [],
      requires_creatives: false,
    },
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    listing: { id: 'listing', title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: viewer === 'provider',
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    paid_at: '2026-12-01T10:05:00Z',
    start_deadline: null,
    work_started_at: disputed ? '2026-12-02T10:00:00Z' : null,
    work_start_blocker: null,
    canceled_at: status === 'canceled' ? '2026-12-03T08:00:00Z' : null,
    cancel_reason: status === 'canceled' ? 'customer_canceled' : null,
    review_started_at: null,
    completed_at: null,
    dispute_outcome: disputed ? 'full_refund' : null,
    dispute_refund_uah: disputed ? '3000.00' : null,
    refunds: [
      {
        id: 'r1',
        amount_uah: '3000.00',
        card: viewer === 'customer' ? '444403******1902' : null,
        failure_reason: null,
        created_at: '2026-12-05T09:00:00Z',
        completed_at: state.refund.status === 'pending' ? null : '2026-12-05T09:00:00Z',
        ...state.refund,
      },
    ],
  });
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
    if (path.endsWith('/auth/refresh')) {
      return route.fulfill({
        status: 200,
        headers,
        json: {
          access_token: 'token',
          token_type: 'bearer',
          expires_in: 900,
          account: {
            ...me,
            email: 'me@example.com',
            phone: '+380671234567',
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path === `/api/v1/orders/${ORDER_ID}/dispute`) {
      return route.fulfill({
        status: 200,
        headers,
        json: {
          id: 'd1',
          opened_by: customer,
          explanation: 'The banner was never published.',
          files: [],
          created_at: '2026-12-04T10:00:00Z',
          evidence_due_at: '2026-12-04T10:00:00Z',
          evidence_period_open: false,
          counter_evidence: [],
          evidence_requests: [],
          resolved_at: '2026-12-05T09:00:00Z',
          resolution_note: 'The provider did not deliver; full refund.',
          outcome: 'full_refund',
          refund_uah: '3000.00',
          provider_share_uah: '0.00',
        },
      });
    }
    if (path === `/api/v1/orders/${ORDER_ID}`) {
      return route.fulfill({ status: 200, headers, json: order() });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return state;
}

const refundPanel = (page: Page) => page.getByRole('region', { name: 'Refund' });

test('a canceled paid order shows the released hold going back to the card', async ({ page }) => {
  await mockApi(page, {
    status: 'canceled',
    refund: { kind: 'hold_release', status: 'succeeded', reason: 'order_ended' },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = refundPanel(page);
  await expect(panel.getByRole('heading', { name: 'Refund' })).toBeVisible();
  await expect(panel).toContainText('3,000 UAH');
  await expect(panel).toContainText('Released');
  await expect(panel).toContainText('To your card 4444 03•• •••• 1902, the one you paid with.');
  await expect(panel).toContainText('Nothing was charged');
  await expect(panel).toContainText('depends on your bank');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a full refund after a dispute is shown until Mono completes it', async ({ page }) => {
  const state = await mockApi(page, {
    status: 'done',
    refund: { kind: 'charge_refund', status: 'pending', reason: 'dispute_refund' },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = refundPanel(page);
  await expect(panel).toContainText('Refund in progress');
  await expect(panel).toContainText('A moderator resolved the dispute with a full refund.');
  await expect(panel).toContainText('5–10 business days');
  await expect(page.getByRole('region', { name: 'Work', exact: true })).toContainText(
    "Completed by a moderator's decision on the dispute",
  );
  const dispute = page.getByRole('region', { name: 'Dispute' });
  await expect(dispute).toContainText('A moderator resolved this dispute on December 5, 2026');
  await expect(dispute).toContainText('The provider did not deliver; full refund.');
  await expect(page.getByText('withheld')).toHaveCount(0);
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  state.refund.status = 'succeeded';
  await page.reload();

  await expect(panel).toContainText('Refunded');
  await expect(panel).toContainText('Mono completed the refund on December 5, 2026');
});

test("the provider sees the refund but not the customer's card", async ({ page }) => {
  await mockApi(page, {
    viewer: 'provider',
    status: 'done',
    refund: { kind: 'charge_refund', status: 'succeeded', reason: 'dispute_refund' },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = refundPanel(page);
  await expect(panel).toContainText('Refunded');
  await expect(panel).toContainText("To the customer's card they paid with.");
  await expect(panel).not.toContainText('1902');
});

test('a refund Mono could not make says so', async ({ page }) => {
  await mockApi(page, {
    status: 'done',
    refund: {
      kind: 'charge_refund',
      status: 'failed',
      reason: 'dispute_refund',
      failure_reason: 'Card closed',
    },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = refundPanel(page);
  await expect(panel).toContainText('Refund failed');
  await expect(panel).toContainText('Mono could not return the money (Card closed)');
  await expect(panel).toContainText('Contact Adify support.');
});
