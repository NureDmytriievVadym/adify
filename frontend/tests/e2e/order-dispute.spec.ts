import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '6c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a96';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

interface Options {
  status?: 'in_progress' | 'in_review' | 'disputed' | 'paid';
  reject?: string;
}

async function mockApi(page: Page, { status = 'in_progress', reject }: Options = {}) {
  let state: string = status;
  const sent: string[] = [];
  const dispute = {
    id: 'd1',
    opened_by: customer,
    explanation: 'The banner was published on the wrong page.',
    files: [
      {
        id: 'f1',
        filename: 'shot.png',
        content_type: 'image/png',
        size: 2048,
        url: `/api/v1/orders/${ORDER_ID}/evidence/e1/files/f1`,
        created_at: '2026-12-08T10:00:00Z',
      },
    ],
    created_at: '2026-12-08T10:00:00Z',
    evidence_due_at: '2026-12-11T10:00:00Z',
    evidence_period_open: true,
    counter_evidence: [],
    evidence_requests: [],
    resolved_at: null,
    resolution_note: null,
    outcome: null,
    refund_uah: null,
    provider_share_uah: null,
  };
  const order = () => ({
    id: ORDER_ID,
    status: state,
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    commission_percent: '10.00',
    platform_fee_uah: '300.00',
    provider_payout_uah: '2700.00',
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
    listing: { id: LISTING_ID, title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: false,
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    paid_at: '2026-12-01T10:05:00Z',
    start_deadline: null,
    work_started_at: '2026-12-02T10:00:00Z',
    work_start_blocker: null,
    canceled_at: null,
    cancel_reason: null,
    review_started_at: null,
    completed_at: null,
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
            ...customer,
            email: 'me@example.com',
            phone: '+380671234567',
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute`)) {
      if (request.method() === 'POST') {
        sent.push(request.postData() ?? '');
        if (reject) {
          return route.fulfill({
            status: 409,
            headers,
            json: { detail: [{ loc: ['body'], msg: reject, type: 'review_window_closed' }] },
          });
        }
        state = 'disputed';
        return route.fulfill({ status: 201, headers, json: dispute });
      }
      return route.fulfill({ status: 200, headers, json: dispute });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order() });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return sent;
}

const panel = (page: Page) => page.getByRole('region', { name: 'Dispute' });

test('opens a dispute with an explanation and a file after confirming', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Open a dispute' }).click();
  await page.getByLabel('What went wrong?').fill('The banner was published on the wrong page.');
  await page
    .getByLabel('Files for the dispute (optional)')
    .setInputFiles({ name: 'shot.png', mimeType: 'image/png', buffer: Buffer.from('89504e47') });
  await panel(page).getByRole('button', { name: 'Submit dispute' }).click();
  expect(sent).toEqual([]);
  await page.getByRole('dialog').getByRole('button', { name: 'Open dispute' }).click();

  await expect(page.locator('.order-state')).toHaveText('Disputed');
  await expect(panel(page).getByText('Opened by Olena Koval')).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'shot.png' })).toBeVisible();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toContain('wrong page');
});

test('asks for an explanation before anything is sent', async ({ page }) => {
  const sent = await mockApi(page, { status: 'in_review' });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Open a dispute' }).click();
  await panel(page).getByRole('button', { name: 'Submit dispute' }).click();

  await expect(panel(page).getByRole('alert')).toHaveText('Explain what went wrong.');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(sent).toEqual([]);
});

test('shows why the API refuses a dispute', async ({ page }) => {
  await mockApi(page, { status: 'in_review', reject: 'The review window has ended.' });
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Open a dispute' }).click();
  await page.getByLabel('What went wrong?').fill('Too late?');
  await panel(page).getByRole('button', { name: 'Submit dispute' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Open dispute' }).click();

  await expect(panel(page).getByRole('alert')).toHaveText('The review window has ended.');
});

test('a disputed order shows the dispute and has no accessibility violations', async ({ page }) => {
  await mockApi(page, { status: 'disputed' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByText('The banner was published on the wrong page.')).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'Open a dispute' })).toHaveCount(0);
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('an order before work starts offers no dispute', async ({ page }) => {
  await mockApi(page, { status: 'paid' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.locator('.order-state')).toHaveText('Paid');
  await expect(panel(page)).toHaveCount(0);
});
