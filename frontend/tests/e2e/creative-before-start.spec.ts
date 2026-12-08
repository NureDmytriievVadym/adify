import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-056 (FR-124): Start work waits for a validated creative when the order's
// technical-requirements snapshot asks the customer for one.

const ORDER_ID = '3a8c7f2e-1b4d-4e6a-9c5f-8d2b7e1a4c63';
const BLOCKER = 'No validated creative';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

const sizeCheck = (passed: boolean) => ({
  name: 'dimensions',
  label: 'Dimensions',
  passed,
  actual: passed ? '728×90 px' : '100×100 px',
  allowed: '728×90, 300×250 px',
});

const creative = {
  id: 'c1',
  version: 1,
  text: null,
  filename: 'banner.png',
  content_type: 'image/png',
  size: 2048,
  width: 728,
  height: 90,
  duration_seconds: null,
  report: [sizeCheck(true)],
  url: `/api/v1/orders/${ORDER_ID}/creatives/c1/file`,
  created_at: '2026-11-10T11:00:00Z',
};

interface Options {
  viewer: 'customer' | 'provider';
  requiresCreatives?: boolean;
  // Whether each upload, in turn, passes validation.
  uploads?: boolean[];
  cancelReason?: 'no_validated_creative';
}

// The preview runs without the API; this mock keeps one order across viewers and reloads.
async function mockApi(page: Page, options: Options) {
  const state = { viewer: options.viewer, status: options.cancelReason ? 'canceled' : 'paid' };
  const required = options.requiresCreatives ?? true;
  const results = [...(options.uploads ?? [])];
  const creatives: object[] = [];
  const calls: string[] = [];

  const order = () => ({
    id: ORDER_ID,
    status: state.status,
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    commission_percent: '10.00',
    platform_fee_uah: '300.00',
    provider_payout_uah: '2700.00',
    deadline: null,
    stages: [],
    evidence: [],
    change_requests: [],
    requirements: {
      listing_type: 'offer',
      category: required ? 'website-banners' : 'sponsored-articles',
      has_requirements: false,
      specs: [],
      requires_creatives: required,
      preset: required
        ? {
            formats: ['JPG', 'PNG', 'GIF'],
            dimensions: [{ width: 728, height: 90 }],
            max_file_size_kb: 150,
            max_duration_seconds: null,
          }
        : null,
    },
    creatives,
    creative_upload_allowed: state.viewer === 'customer' && state.status === 'paid' && required,
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    listing: { id: 'listing', title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: state.viewer === 'provider',
    customer,
    provider,
    created_at: '2026-11-10T10:00:00Z',
    paid_at: '2026-11-10T10:05:00Z',
    start_deadline: state.status === 'paid' ? '2026-11-17T10:05:00Z' : null,
    work_started_at: state.status === 'in_progress' ? '2026-11-12T09:30:00Z' : null,
    work_start_blocker:
      state.status === 'paid' && required && creatives.length === 0 ? BLOCKER : null,
    canceled_at: state.status === 'canceled' ? '2026-11-17T10:10:00Z' : null,
    cancel_reason: options.cancelReason ?? null,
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
    calls.push(`${request.method()} ${path}`);
    if (path.endsWith('/auth/refresh')) {
      const me = state.viewer === 'customer' ? customer : provider;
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
    if (path.endsWith(`/orders/${ORDER_ID}/creatives`)) {
      const accepted = results.shift() ?? true;
      if (accepted) creatives.push(creative);
      return route.fulfill({
        status: 200,
        headers,
        json: { accepted, report: [sizeCheck(accepted)], order: order() },
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/start`)) {
      if (state.status !== 'paid' || order().work_start_blocker) {
        return route.fulfill({
          status: 409,
          headers,
          json: {
            detail: [
              {
                loc: ['body'],
                msg: `${BLOCKER}: the customer must attach one.`,
                type: 'no_validated_creative',
              },
            ],
          },
        });
      }
      state.status = 'in_progress';
      return route.fulfill({ status: 200, headers, json: order() });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order() });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });

  return {
    calls,
    // Signs in as the other participant on the next load of the page.
    viewAs: async (viewer: Options['viewer']) => {
      state.viewer = viewer;
      await page.reload();
    },
  };
}

const png = { name: 'banner.png', mimeType: 'image/png', buffer: Buffer.from('89504e47', 'hex') };

async function upload(page: Page) {
  await page.getByLabel('Creative file').setInputFiles(png);
  await page.getByRole('button', { name: 'Check and upload' }).click();
}

test('without a creative Start work is disabled and says why', async ({ page }) => {
  const { calls } = await mockApi(page, { viewer: 'provider' });
  await page.goto(`/orders/${ORDER_ID}`);

  const start = page.getByRole('button', { name: 'Start work' });
  await expect(start).toBeDisabled();
  await expect(start).toHaveAccessibleDescription(
    /^No validated creative\. The customer must attach a creative that passes validation/,
  );
  await expect(page.getByText('No validated creative yet.')).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
  expect(calls).not.toContain(`POST /api/v1/orders/${ORDER_ID}/start`);
});

test('an order whose requirements ask for no creative starts without one', async ({ page }) => {
  const { calls } = await mockApi(page, { viewer: 'provider', requiresCreatives: false });
  await page.goto(`/orders/${ORDER_ID}`);

  const creatives = page.getByRole('region', { name: 'Creatives' });
  await expect(creatives.getByText('Creatives are optional for this order.')).toBeVisible();
  await expect(page.getByText(BLOCKER)).toHaveCount(0);
  await page.getByRole('button', { name: 'Start work' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Start work' }).click();

  await expect(page.locator('.order-state')).toHaveText('In progress');
  expect(calls).toContain(`POST /api/v1/orders/${ORDER_ID}/start`);
});

test('a failing creative keeps Start work disabled; a valid one enables it', async ({ page }) => {
  const { viewAs } = await mockApi(page, { viewer: 'customer', uploads: [false, true] });
  await page.goto(`/orders/${ORDER_ID}`);

  const waiting = page.locator('#start-blocker');
  await expect(waiting).toContainText(
    'No validated creative. The provider can start work only after you attach a creative that passes validation.',
  );
  await expect(page.getByText(/^Attach it before November 17, 2026/)).toBeVisible();
  await expect(waiting.getByRole('link', { name: 'Attach a creative' })).toHaveAttribute(
    'href',
    '#creatives',
  );
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  await upload(page);
  await expect(page.getByText('The creative was rejected and not saved.')).toBeVisible();
  await expect(waiting).toBeVisible();
  await viewAs('provider');
  await expect(page.getByRole('button', { name: 'Start work' })).toBeDisabled();

  await viewAs('customer');
  await upload(page);
  await expect(page.getByText('The creative passed validation and was added.')).toBeVisible();
  await expect(waiting).toHaveCount(0);
  await expect(
    page.getByText(/^Waiting for the provider to start work by November 17/),
  ).toBeVisible();
  await viewAs('provider');
  const start = page.getByRole('button', { name: 'Start work' });
  await expect(start).toBeEnabled();
  await start.click();
  await page.getByRole('dialog').getByRole('button', { name: 'Start work' }).click();
  await expect(page.locator('.order-state')).toHaveText('In progress');
});

test('an order canceled while waiting for a creative says why', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', cancelReason: 'no_validated_creative' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.locator('.order-state')).toHaveText('Canceled');
  await expect(
    page.getByText(
      'no creative passed validation before the start deadline, so work could not start. Mono released the held funds to the customer.',
    ),
  ).toBeVisible();
});
