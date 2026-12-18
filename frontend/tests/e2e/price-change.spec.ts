import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '2b0c7a51-7e1f-4c4f-9a0b-5d6e7f8a9b10';
const CHANGE_ID = '7d1e2f30-4a5b-4c6d-8e9f-0a1b2c3d4e5f';
const PAGE_URL = 'https://pay.mbnk.biz/difference';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

type Status = 'awaiting_payment' | 'paid' | 'in_progress' | 'disputed';

interface Options {
  viewer: 'customer' | 'provider';
  status: Status;
  // A proposal waiting for an answer, made by this participant.
  pendingBy?: 'customer' | 'provider';
  newPrice?: string;
}

interface Change {
  id: string;
  old_price_uah: string;
  new_price_uah: string;
  status: string;
  proposed_by: typeof customer | typeof provider;
  proposed_at: string;
  answered_by: typeof customer | typeof provider | null;
  answered_at: string | null;
  provider_payout_uah: string;
  amount_due_uah: string | null;
  refunded_uah: string | null;
}

// The preview runs without the API; this mock applies the ADY-024 rules for a 3,000 UAH order.
async function mockApi(page: Page, { viewer, status, pendingBy, newPrice = '3500.00' }: Options) {
  const me = viewer === 'customer' ? customer : provider;
  const calls: string[] = [];
  const now = '2026-12-08T12:00:00Z';
  const changes: Change[] = [];
  // ADY-029: refunds the order page lists; a lower price after the charge adds one.
  const refunds: object[] = [];
  const propose = (by: typeof customer | typeof provider, price: string) =>
    changes.push({
      id: CHANGE_ID,
      old_price_uah: state.price_uah,
      new_price_uah: price,
      status: 'pending',
      proposed_by: by,
      proposed_at: '2026-12-08T09:00:00Z',
      answered_by: null,
      answered_at: null,
      provider_payout_uah: (Number(price) * 0.9).toFixed(2),
      amount_due_uah: null,
      refunded_uah: null,
    });
  const state = {
    status: status as string,
    price_uah: '3000.00',
    payment_context: 'initial',
    payment_return_status: null as string | null,
    additional_amount_due: null as string | null,
  };
  if (pendingBy) propose(pendingBy === 'customer' ? customer : provider, newPrice);
  const started = status === 'in_progress' || status === 'disputed';
  // Mono's page is stubbed so the redirect stays local.
  await page.route(PAGE_URL, (route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Mono payment</h1>' }),
  );
  const order = () => {
    const pending = changes.some((c) => c.status === 'pending');
    const blocked = state.status === 'disputed';
    return {
      id: ORDER_ID,
      ...state,
      amount_due_uah:
        state.status !== 'awaiting_payment'
          ? null
          : state.payment_context === 'additional'
            ? state.additional_amount_due
            : state.price_uah,
      price_changes: changes,
      refunds,
      dispute_outcome: null,
      dispute_refund_uah: null,
      price_change_allowed: !blocked && !pending,
      price_change_blocker: blocked
        ? 'The price cannot change while the order is disputed; a moderator decides it.'
        : null,
      details: 'Homepage banner for two weeks.',
      commission_percent: '10.00',
      platform_fee_uah: (Number(state.price_uah) * 0.1).toFixed(2),
      provider_payout_uah: (Number(state.price_uah) * 0.9).toFixed(2),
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
      paid_at: status === 'awaiting_payment' ? null : '2026-12-01T10:05:00Z',
      start_deadline: null,
      work_started_at: started ? '2026-12-02T10:00:00Z' : null,
      work_start_blocker: null,
      canceled_at: null,
      cancel_reason: null,
      review_started_at: null,
      completed_at: null,
    };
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
    calls.push(`${request.method()} ${path}`);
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
    const base = `/api/v1/orders/${ORDER_ID}`;
    if (path === `${base}/dispute`) {
      return route.fulfill({
        headers,
        json: {
          id: 'd1',
          opened_by: customer,
          explanation: 'The banner was published on the wrong page.',
          files: [],
          created_at: '2026-12-07T10:00:00Z',
          evidence_due_at: '2026-12-10T10:00:00Z',
          evidence_period_open: true,
          counter_evidence: [],
          evidence_requests: [],
          resolved_at: null,
          resolution_note: null,
          outcome: null,
          refund_uah: null,
          provider_share_uah: null,
        },
      });
    }
    if (path === `${base}/payment` && request.method() === 'POST') {
      return route.fulfill({
        status: 201,
        headers,
        json: {
          status: 'created',
          amount_uah: state.additional_amount_due ?? state.price_uah,
          page_url: PAGE_URL,
          failure_reason: null,
          created_at: now,
        },
      });
    }
    if (path === `${base}/price-changes` && request.method() === 'POST') {
      const { price_uah } = request.postDataJSON() as { price_uah: string };
      propose(me, Number(price_uah).toFixed(2));
      return route.fulfill({ status: 201, headers, json: order() });
    }
    if (path.startsWith(`${base}/price-changes/`)) {
      const change = changes[0];
      const verb = path.split('/').pop();
      Object.assign(change, { answered_by: me, answered_at: now });
      if (verb === 'accept') {
        const difference = Number(change.new_price_uah) - Number(state.price_uah);
        change.status = 'accepted';
        if (state.status !== 'awaiting_payment' && difference > 0) {
          change.amount_due_uah = difference.toFixed(2);
          Object.assign(state, {
            payment_return_status: state.status,
            status: 'awaiting_payment',
            payment_context: 'additional',
            additional_amount_due: difference.toFixed(2),
          });
        } else if (started && difference < 0) {
          change.refunded_uah = (-difference).toFixed(2);
          refunds.push({
            id: 'r1',
            kind: 'charge_refund',
            status: 'pending',
            reason: 'price_change',
            amount_uah: change.refunded_uah,
            card: null,
            failure_reason: null,
            created_at: now,
            completed_at: null,
          });
        }
        state.price_uah = change.new_price_uah;
      } else {
        change.status = verb === 'decline' ? 'declined' : 'withdrawn';
      }
      return route.fulfill({ headers, json: order() });
    }
    if (path === base) return route.fulfill({ headers, json: order() });
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return calls;
}

const panel = (page: Page) => page.getByRole('region', { name: 'Price', exact: true });

// Accepting and declining open a confirmation in the middle of the screen first.
async function confirm(page: Page, title: string, label: string) {
  const dialog = page.getByRole('dialog', { name: title });
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await dialog.getByRole('button', { name: label }).click();
  await expect(dialog).toBeHidden();
}

test('the provider proposes a new price on an order awaiting payment', async ({ page }) => {
  const calls = await mockApi(page, { viewer: 'provider', status: 'awaiting_payment' });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Propose a new price' }).click();
  await panel(page).getByLabel('New price in UAH').fill('3500');
  await panel(page).getByRole('button', { name: 'Propose price' }).click();

  await expect(panel(page).getByText('You proposed 3,500 UAH')).toBeVisible();
  await expect(panel(page).getByText(/The provider would receive 3,150 UAH/)).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'Withdraw proposal' })).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
  expect(calls).toContain(`POST /api/v1/orders/${ORDER_ID}/price-changes`);
});

test('a proposal is checked before it is sent', async ({ page }) => {
  const calls = await mockApi(page, { viewer: 'customer', status: 'paid' });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Propose a new price' }).click();
  await panel(page).getByRole('button', { name: 'Propose price' }).click();
  await expect(panel(page).getByRole('alert')).toHaveText('Enter the new price in UAH.');
  await panel(page).getByLabel('New price in UAH').fill('3000');
  await panel(page).getByRole('button', { name: 'Propose price' }).click();
  await expect(panel(page).getByRole('alert')).toHaveText(
    'Propose a price different from the agreed one.',
  );
  await panel(page).getByLabel('New price in UAH').fill('12.345');
  await panel(page).getByRole('button', { name: 'Propose price' }).click();
  await expect(panel(page).getByRole('alert')).toHaveText(
    'Use at most two decimals, for example 3500.50.',
  );

  expect(calls.filter((call) => call.includes('/price-changes'))).toEqual([]);
});

test('the customer accepts a higher price and pays only the difference', async ({ page }) => {
  const calls = await mockApi(page, { viewer: 'customer', status: 'paid', pendingBy: 'provider' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByText('Digital Daily proposed 3,500 UAH')).toBeVisible();
  await panel(page).getByRole('button', { name: 'Accept new price' }).click();
  const dialog = page.getByRole('dialog', { name: 'Accept 3,500 UAH?' });
  await expect(dialog).toContainText('difference of 500 UAH');
  await expect(dialog).toContainText('returns to “paid”');
  await confirm(page, 'Accept 3,500 UAH?', 'Accept new price');

  await expect(page.locator('.order-state')).toHaveText('Awaiting payment');
  const payment = page.getByRole('region', { name: 'Payment' });
  await expect(payment).toContainText('only the difference of 500 UAH');
  const history = panel(page).getByRole('listitem');
  await expect(history).toContainText('3,000 UAH → 3,500 UAH');
  await expect(history).toContainText('Proposed by Digital Daily');
  await expect(history).toContainText('accepted by Olena Koval');
  await expect(history).toContainText('The customer had to pay the difference of 500 UAH.');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  await payment.getByRole('button', { name: 'Pay 500 UAH' }).click();
  await expect(page).toHaveURL(PAGE_URL);
  expect(calls).toContain(`POST /api/v1/orders/${ORDER_ID}/price-changes/${CHANGE_ID}/accept`);
  expect(calls).toContain(`POST /api/v1/orders/${ORDER_ID}/payment`);
});

test('a lower price after work started is refunded in part', async ({ page }) => {
  await mockApi(page, {
    viewer: 'provider',
    status: 'in_progress',
    pendingBy: 'customer',
    newPrice: '2500.00',
  });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Accept new price' }).click();
  await expect(page.getByRole('dialog', { name: 'Accept 2,500 UAH?' })).toContainText(
    'Mono refunds 500 UAH of the charge to the customer.',
  );
  await confirm(page, 'Accept 2,500 UAH?', 'Accept new price');

  await expect(page.locator('.order-meta')).toContainText('2,500 UAH');
  await expect(panel(page)).toContainText("A refund of 500 UAH to the customer's card");
  const refund = page.getByRole('region', { name: 'Refund' });
  await expect(refund).toContainText('500 UAH');
  await expect(refund).toContainText('Refund in progress');
  await expect(refund).toContainText('The agreed price was lowered after the payment was charged.');
});

test('the other participant declines and the proposer withdraws', async ({ page }) => {
  await mockApi(page, { viewer: 'provider', status: 'paid', pendingBy: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Decline' }).click();
  await confirm(page, 'Decline the new price?', 'Decline');

  await expect(panel(page).getByRole('listitem')).toContainText('declined by Digital Daily');
  await expect(page.locator('.order-meta')).toContainText('3,000 UAH');
  await expect(panel(page).getByRole('button', { name: 'Propose a new price' })).toBeVisible();
});

test('the proposer can withdraw a waiting proposal', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', status: 'paid', pendingBy: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByRole('button', { name: 'Accept new price' })).toHaveCount(0);
  await panel(page).getByRole('button', { name: 'Withdraw proposal' }).click();

  await expect(panel(page).getByRole('listitem')).toContainText('withdrawn by Olena Koval');
});

test('a disputed order offers no price change', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', status: 'disputed', pendingBy: 'provider' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page)).toContainText(
    'The price cannot change while the order is disputed; a moderator decides it.',
  );
  await expect(panel(page).getByRole('button', { name: 'Accept new price' })).toHaveCount(0);
  await expect(panel(page).getByRole('button', { name: 'Propose a new price' })).toHaveCount(0);
});
