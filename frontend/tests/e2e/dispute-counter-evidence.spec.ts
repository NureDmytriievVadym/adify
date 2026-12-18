import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-031 (FR-089, FR-090): the other participant answers a dispute with counter-evidence
// until the period ends, and a moderator decides only after that.

const ORDER_ID = '6c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a96';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';
const DUE = '2026-12-15T12:34:00Z';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };
const moderator = { id: '9', display_name: 'Mira Moderator', role: 'moderator' as const };

type Viewer = typeof customer | typeof provider | typeof moderator;

interface Options {
  viewer?: Viewer;
  periodOpen?: boolean;
}

test.use({ timezoneId: 'Europe/Kyiv' });

async function mockApi(page: Page, { viewer = provider, periodOpen = true }: Options = {}) {
  const sent: { path: string; body: string }[] = [];
  let status = 'disputed';
  let resolvedAt: string | null = null;
  let resolutionNote: string | null = null;
  const counterEvidence: object[] = [];
  const dispute = () => ({
    id: 'd1',
    opened_by: customer,
    explanation: 'The banner was published on the wrong page.',
    files: [],
    created_at: '2026-12-10T12:34:00Z',
    evidence_due_at: DUE,
    evidence_period_open: periodOpen,
    counter_evidence: counterEvidence,
    evidence_requests: [],
    resolved_at: resolvedAt,
    resolution_note: resolutionNote,
    outcome: resolvedAt ? 'full_refund' : null,
    refund_uah: resolvedAt ? '3000.00' : null,
    provider_share_uah: resolvedAt ? '0.00' : null,
  });
  const disputedOrder = () => ({
    id: ORDER_ID,
    listing_title: 'Your brand on a design journal',
    status,
    price_uah: '3000.00',
    commission_percent: '10.00',
    details: 'Homepage banner for two weeks.',
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    work_started_at: '2026-12-02T10:00:00Z',
  });
  const order = () => ({
    id: ORDER_ID,
    status,
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    commission_percent: '10.00',
    platform_fee_uah: '300.00',
    provider_payout_uah: '2700.00',
    deadline: null,
    stages: [],
    evidence: counterEvidence,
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
    dispute_outcome: resolvedAt ? 'full_refund' : null,
    dispute_refund_uah: resolvedAt ? '3000.00' : null,
    refunds: [],
    price_changes: [],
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
    const json = (body: unknown, code = 200) =>
      route.fulfill({ status: code, headers, json: body });
    if (path.endsWith('/auth/refresh')) {
      return json({
        access_token: 'token',
        token_type: 'bearer',
        expires_in: 900,
        account: {
          ...viewer,
          email: 'me@example.com',
          phone: '+380671234567',
          status: 'active',
          email_verified: true,
          phone_verified: true,
        },
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute/counter-evidence`)) {
      sent.push({ path, body: request.postData() ?? '' });
      counterEvidence.push({
        id: `e${counterEvidence.length + 1}`,
        author: provider,
        note: 'The banner went live on the agreed page.',
        files: [
          {
            id: 'f1',
            filename: 'live.png',
            content_type: 'image/png',
            size: 2048,
            url: `/api/v1/orders/${ORDER_ID}/evidence/e1/files/f1`,
            created_at: '2026-12-11T09:00:00Z',
          },
        ],
        created_at: '2026-12-11T09:00:00Z',
      });
      return json(dispute(), 201);
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute/resolve`)) {
      sent.push({ path, body: request.postData() ?? '' });
      status = 'done';
      resolvedAt = '2026-12-16T08:00:00Z';
      resolutionNote = JSON.parse(request.postData() ?? '{}').note;
      return json({
        order_id: ORDER_ID,
        status,
        dispute_outcome: 'full_refund',
        refund_uah: '3000.00',
        provider_share_uah: '0.00',
        refunds: [],
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute`)) return json(dispute());
    if (path.endsWith(`/orders/${ORDER_ID}`)) return json(order());
    if (path.endsWith('/moderation/disputes')) {
      return json([
        {
          order: { ...disputedOrder(), id: 'ready-order', listing_title: 'Podcast mention' },
          opened_by: provider,
          created_at: '2026-12-01T10:00:00Z',
          evidence_due_at: '2026-12-04T10:00:00Z',
          evidence_period_open: false,
          counter_evidence_count: 1,
        },
        {
          order: disputedOrder(),
          opened_by: customer,
          created_at: '2026-12-10T12:34:00Z',
          evidence_due_at: DUE,
          evidence_period_open: true,
          counter_evidence_count: 0,
        },
      ]);
    }
    if (path.endsWith(`/moderation/disputes/${ORDER_ID}`)) {
      return json({ order: disputedOrder(), dispute: dispute(), evidence: counterEvidence });
    }
    return json({ detail: [] }, 404);
  });
  return sent;
}

const panel = (page: Page) => page.getByRole('region', { name: 'Dispute' });

async function axe(page: Page) {
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
}

// Acceptance 2: the other participant uploads counter-evidence.

test('the other participant sees the deadline and adds counter-evidence', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByText('You can add counter-evidence until')).toContainText(
    'December 15, 2026',
  );
  await expect(panel(page).getByText('You have not added counter-evidence yet.')).toBeVisible();
  await page.getByLabel('Your side of the story').fill('The banner went live on the agreed page.');
  await page
    .getByLabel('Files (optional)')
    .setInputFiles({ name: 'live.png', mimeType: 'image/png', buffer: Buffer.from('89504e47') });
  await panel(page).getByRole('button', { name: 'Add counter-evidence' }).click();

  await expect(panel(page).getByRole('status')).toHaveText(
    'Your counter-evidence was added. The moderator will see it.',
  );
  await expect(panel(page).getByRole('button', { name: 'live.png' })).toBeVisible();
  await expect(page.getByLabel('Your side of the story')).toHaveValue('');
  expect(sent).toHaveLength(1);
  expect(sent[0].body).toContain('agreed page');
  await axe(page);
});

test('an empty answer is explained before anything is sent', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/orders/${ORDER_ID}`);

  await panel(page).getByRole('button', { name: 'Add counter-evidence' }).click();

  await expect(panel(page).getByRole('alert')).toHaveText('Add a note or at least one file.');
  expect(sent).toEqual([]);
});

test('the participant who opened the dispute sees the deadline but no form', async ({ page }) => {
  await mockApi(page, { viewer: customer });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByText('Digital Daily can add counter-evidence until')).toBeVisible();
  await expect(
    panel(page).getByText('Digital Daily has not added counter-evidence yet.'),
  ).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'Add counter-evidence' })).toHaveCount(0);
});

test('after the period the form is gone', async ({ page }) => {
  await mockApi(page, { periodOpen: false });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(panel(page).getByText('The counter-evidence period ended on')).toContainText(
    'December 15, 2026',
  );
  await expect(panel(page).getByRole('button', { name: 'Add counter-evidence' })).toHaveCount(0);
});

// Acceptance 3: the moderator's decision waits for the period, and the deadline is shown.

test('the moderator queue shows which disputes can be decided', async ({ page }) => {
  await mockApi(page, { viewer: moderator });
  await page.goto('/staff/disputes');

  const rows = page.getByRole('row');
  await expect(rows.nth(1)).toContainText('Podcast mention');
  await expect(rows.nth(1)).toContainText('Ready to decide');
  await expect(rows.nth(2)).toContainText('Your brand on a design journal');
  await expect(rows.nth(2)).toContainText('From December 15, 2026');
  await axe(page);

  await page.getByRole('link', { name: 'Your brand on a design journal' }).click();
  await expect(page).toHaveURL(`/staff/disputes/${ORDER_ID}`);
});

test('a moderator cannot decide before the counter-evidence period ends', async ({ page }) => {
  const sent = await mockApi(page, { viewer: moderator });
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  const decide = page.getByRole('button', { name: 'Decide' });
  await expect(page.getByRole('heading', { name: 'Your brand on a design journal' })).toBeVisible();
  await expect(decide).toBeDisabled();
  await expect(decide).toHaveAccessibleDescription(
    /The other participant can add evidence until December 15, 2026.*You can decide after that\./,
  );
  await expect(page.getByLabel('Reason for the decision')).toBeDisabled();
  await expect(page.getByRole('radio', { name: /Refund the customer in full/ })).toBeDisabled();
  expect(sent).toEqual([]);
  await axe(page);
});

test('after the period a moderator decides with a written reason', async ({ page }) => {
  const sent = await mockApi(page, { viewer: moderator, periodOpen: false });
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await page.getByRole('radio', { name: /Refund the customer in full/ }).check();
  const decide = page.getByRole('button', { name: 'Refund in full' });
  await expect(decide).toBeEnabled();
  await decide.click();
  await expect(page.getByRole('alert')).toHaveText('Explain the decision.');
  await page.getByLabel('Reason for the decision').fill('The banner was never on the agreed page.');
  await decide.click();
  await page.getByRole('dialog').getByRole('button', { name: 'Refund in full' }).click();

  await expect(page.getByText('Resolved on December 16, 2026')).toContainText(
    'the customer gets a full refund of 3,000 UAH',
  );
  expect(sent.map((item) => item.path)).toEqual([`/api/v1/orders/${ORDER_ID}/dispute/resolve`]);
  expect(JSON.parse(sent[0].body)).toEqual({
    outcome: 'full_refund',
    note: 'The banner was never on the agreed page.',
  });
});

test('participants cannot open the moderator dispute view', async ({ page }) => {
  await mockApi(page, { viewer: customer });
  await page.goto('/staff/disputes');

  await expect(page.getByRole('heading', { name: 'Moderators only' })).toBeVisible();
});
