import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-064 (FR-044, FR-120, FR-121): after work starts a creative is replaced only when the
// provider agrees; a failing proposal changes nothing; a dispute blocks both participants.

const ORDER_ID = '5b9d2c1e-7a4f-4d3b-8e6a-2f1c9b8d7e54';
const BLOCKED = 'Creatives cannot be replaced while the order is disputed.';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

const sizeCheck = (passed: boolean, actual: string) => ({
  name: 'dimensions',
  label: 'Dimensions',
  passed,
  actual,
  allowed: '728×90, 300×250 px',
});

interface Creative {
  id: string;
  version: number;
  filename: string;
  width: number;
  height: number;
  created_at: string;
  replaced_at: string | null;
  replaced_by_version: number | null;
}

interface Replacement {
  id: string;
  creative_id: string;
  creative_version: number;
  reason: string | null;
  filename: string;
  status: 'pending' | 'agreed' | 'declined' | 'withdrawn';
  requested_at: string;
  answered_at: string | null;
  agreed_at: string | null;
  new_version: number | null;
}

interface Options {
  viewer: 'customer' | 'provider';
  status?: 'in_progress' | 'in_review' | 'disputed';
  // Whether each proposal, in turn, passes validation.
  uploads?: boolean[];
  pending?: boolean;
}

// The preview runs without the API; this mock keeps one order across viewers and reloads.
async function mockApi(page: Page, options: Options) {
  const state = { viewer: options.viewer, status: options.status ?? 'in_progress' };
  const results = [...(options.uploads ?? [])];
  const creatives: Creative[] = [
    {
      id: 'c1',
      version: 1,
      filename: 'spring-sale.png',
      width: 728,
      height: 90,
      created_at: '2026-11-10T11:00:00Z',
      replaced_at: null,
      replaced_by_version: null,
    },
  ];
  const replacements: Replacement[] = [];
  const calls: string[] = [];

  const propose = (reason: string | null): Replacement => ({
    id: `r${replacements.length + 1}`,
    creative_id: 'c1',
    creative_version: 1,
    reason,
    filename: `summer-sale-${replacements.length + 1}.png`,
    status: 'pending',
    requested_at: `2026-11-1${replacements.length + 2}T09:00:00Z`,
    answered_at: null,
    agreed_at: null,
    new_version: null,
  });
  if (options.pending) replacements.push(propose('The sale moved to next week.'));

  const party = (who: typeof customer | typeof provider) => who;
  const creativeView = (c: Creative) => ({
    ...c,
    text: null,
    content_type: 'image/png',
    size: 2048,
    duration_seconds: null,
    report: [sizeCheck(true, `${c.width}×${c.height} px`)],
    url: `/api/v1/orders/${ORDER_ID}/creatives/${c.id}/file`,
  });
  const order = () => {
    const pending = replacements.some((r) => r.status === 'pending');
    const working = state.status === 'in_progress' || state.status === 'in_review';
    return {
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
        category: 'website-banners',
        has_requirements: false,
        specs: [],
        requires_creatives: true,
        preset: {
          formats: ['JPG', 'PNG', 'GIF'],
          dimensions: [
            { width: 728, height: 90 },
            { width: 300, height: 250 },
          ],
          max_file_size_kb: 150,
          max_duration_seconds: null,
        },
      },
      creatives: creatives.map(creativeView),
      creative_upload_allowed: false,
      creative_replacements: replacements.map((r) => ({
        ...r,
        text: null,
        content_type: 'image/png',
        size: 4096,
        width: 300,
        height: 250,
        duration_seconds: null,
        report: [sizeCheck(true, '300×250 px')],
        url: `/api/v1/orders/${ORDER_ID}/creative-replacements/${r.id}/file`,
        requested_by: party(customer),
        answered_by: r.answered_at ? party(provider) : null,
      })),
      creative_replacement_allowed:
        state.viewer === 'customer' && working && !pending && creatives.some((c) => !c.replaced_at),
      creative_replacement_blocker: state.status === 'disputed' ? BLOCKED : null,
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
      start_deadline: null,
      work_started_at: '2026-11-11T09:00:00Z',
      work_start_blocker: null,
      canceled_at: null,
      cancel_reason: null,
      review_started_at: state.status === 'in_review' ? '2026-11-12T09:00:00Z' : null,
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
    if (path.endsWith(`/orders/${ORDER_ID}/creative-replacements`)) {
      const accepted = results.shift() ?? true;
      const body = request.postData() ?? '';
      if (accepted) {
        const reason = body.includes('name="reason"') ? 'The sale moved to next week.' : null;
        replacements.push(propose(reason));
      }
      return route.fulfill({
        status: 200,
        headers,
        json: {
          accepted,
          report: [sizeCheck(accepted, accepted ? '300×250 px' : '100×100 px')],
          order: order(),
        },
      });
    }
    const answer = path.match(/creative-replacements\/(r\d+)\/(agree|decline)$/);
    if (answer) {
      const replacement = replacements.find((r) => r.id === answer[1])!;
      replacement.answered_at = '2026-11-15T12:00:00Z';
      if (answer[2] === 'agree') {
        const version = creatives.length + 1;
        creatives.push({
          id: `c${version}`,
          version,
          filename: replacement.filename,
          width: 300,
          height: 250,
          created_at: replacement.answered_at,
          replaced_at: null,
          replaced_by_version: null,
        });
        const old = creatives.find((c) => c.id === replacement.creative_id)!;
        old.replaced_at = replacement.answered_at;
        old.replaced_by_version = version;
        Object.assign(replacement, {
          status: 'agreed',
          agreed_at: replacement.answered_at,
          new_version: version,
        });
      } else {
        replacement.status = 'declined';
      }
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

const png = {
  name: 'summer-sale.png',
  mimeType: 'image/png',
  buffer: Buffer.from('89504e47', 'hex'),
};

async function requestReplacement(page: Page, reason = true) {
  await page.getByRole('button', { name: 'Request a replacement' }).click();
  await expect(page.getByLabel('Creative to replace')).toHaveValue('c1');
  await page.getByLabel('New creative file').setInputFiles(png);
  if (reason)
    await page.getByLabel('Why replace it? (optional)').fill('The sale moved to next week.');
  await page.getByRole('button', { name: 'Check and send request' }).click();
}

async function answer(page: Page, verb: 'Agree to replace' | 'Decline') {
  await page.getByRole('button', { name: verb, exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog
    .getByRole('button', { name: verb === 'Decline' ? 'Decline replacement' : 'Agree to replace' })
    .click();
  await expect(dialog).toBeHidden();
}

test('a requested replacement replaces nothing until the provider answers', async ({ page }) => {
  const { calls } = await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(
    page.getByText(/^Work has started, so a creative is replaced only if/),
  ).toBeVisible();
  await requestReplacement(page);

  await expect(
    page.getByText('The new creative passed validation. The provider has been asked to agree.'),
  ).toBeVisible();
  await expect(page.getByText('Replacement requested for version 1')).toBeVisible();
  await expect(
    page.getByText(/^Waiting for the provider to agree or decline. Version 1 stays in effect/),
  ).toBeVisible();
  await expect(page.getByText('Reason: The sale moved to next week.')).toBeVisible();
  await expect(page.getByText(/^Replaced by version/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Request a replacement' })).toHaveCount(0);
  await expect(page.locator('.order-state')).toHaveText('In progress');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
  expect(calls).toContain(`POST /api/v1/orders/${ORDER_ID}/creative-replacements`);
});

test('the provider declines and the previous creative stays in effect', async ({ page }) => {
  await mockApi(page, { viewer: 'provider', status: 'in_review', pending: true });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByText(/^Agreeing replaces version 1 with this creative/)).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
  await answer(page, 'Decline');

  await expect(
    page.getByText(/^Declined by the provider on November 15, 2026.*version 1 stayed in effect\.$/),
  ).toBeVisible();
  await expect(page.getByText(/^Replaced by version/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Agree to replace' })).toHaveCount(0);
  await expect(page.locator('.order-state')).toHaveText('In review');
});

test('asked again, the provider agrees and the replacement takes effect', async ({ page }) => {
  const { viewAs } = await mockApi(page, { viewer: 'provider', pending: true });
  await page.goto(`/orders/${ORDER_ID}`);
  await answer(page, 'Decline');

  await viewAs('customer');
  await requestReplacement(page, false);
  await expect(page.getByText('Replacement requested for version 1')).toBeVisible();
  await viewAs('provider');
  await answer(page, 'Agree to replace');

  await expect(
    page.getByText(
      /^Replaced by version 2 on November 15, 2026.*, with both participants’ agreement\.$/,
    ),
  ).toBeVisible();
  await expect(page.getByText('Version 2', { exact: true })).toBeVisible();
  await expect(
    page.getByText(/^Agreed on November 15, 2026.* by both participants: it is now version 2\.$/),
  ).toBeVisible();
  await expect(page.getByText(/^Declined by the provider/)).toBeVisible();
  await expect(page.locator('.order-state')).toHaveText('In progress');
});

test('a failing replacement neither replaces the creative nor sends a request', async ({
  page,
}) => {
  await mockApi(page, { viewer: 'customer', uploads: [false] });
  await page.goto(`/orders/${ORDER_ID}`);

  await requestReplacement(page);

  await expect(
    page.getByText(/^The new creative was rejected, so no request was sent and nothing changed/),
  ).toBeVisible();
  await expect(page.getByText('Failed: Dimensions')).toBeVisible();
  await expect(page.getByText('100×100 px, allowed 728×90, 300×250 px')).toBeVisible();
  await expect(page.getByText(/^Replacement requested/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Check and send request' })).toBeVisible();
  await expect(page.locator('.order-state')).toHaveText('In progress');
});

test('a dispute blocks replacements for both participants', async ({ page }) => {
  const { viewAs, calls } = await mockApi(page, {
    viewer: 'customer',
    status: 'disputed',
    pending: true,
  });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByText(BLOCKED)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Request a replacement' })).toHaveCount(0);
  await viewAs('provider');
  await expect(page.getByText(BLOCKED)).toBeVisible();
  await expect(page.getByText('The request waits until the dispute is resolved.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Agree to replace' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Decline' })).toHaveCount(0);
  expect(calls.filter((call) => call.includes('creative-replacements'))).toEqual([]);
});
