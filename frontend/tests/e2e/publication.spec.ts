import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '6c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a97';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

const matched = {
  url: 'https://blog.example.com/posts/summer-sale',
  submitted_at: '2026-12-10T10:00:00Z',
  checked_at: '2026-12-10T10:00:01Z',
  reachable: true,
  status_code: 200,
  domain_result: 'matched',
  matched_domain: 'example.com',
  warnings: [],
};

const mismatched = {
  ...matched,
  reachable: false,
  status_code: 404,
  domain_result: 'mismatch',
  matched_domain: null,
  warnings: [
    { code: 'bad_status', message: 'The page answered with an error.' },
    {
      code: 'domain_mismatch',
      message: 'The link is not on a website the provider has verified in Adify.',
    },
  ],
};

interface Options {
  viewer: 'customer' | 'provider';
  status: 'in_progress' | 'in_review';
  publication?: object | null;
  reject?: string;
}

async function mockApi(page: Page, { viewer, status, publication = null, reject }: Options) {
  const bodies: unknown[] = [];
  const order = {
    id: ORDER_ID,
    status,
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
    review_started_at: status === 'in_review' ? '2026-12-10T10:00:00Z' : null,
    completed_at: null,
  };
  let saved: object | null = publication;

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
            ...(viewer === 'customer' ? customer : provider),
            email: 'me@example.com',
            phone: '+380671234567',
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/publication`)) {
      if (!saved) {
        return route.fulfill({
          status: 404,
          headers,
          json: {
            detail: [{ loc: ['body'], msg: 'No publication URL was submitted.', type: 'x' }],
          },
        });
      }
      return route.fulfill({ status: 200, headers, json: saved });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/review`)) {
      bodies.push(request.postDataJSON());
      if (reject) {
        return route.fulfill({
          status: 422,
          headers,
          json: { detail: [{ loc: ['body'], msg: reject, type: 'publication_url_invalid' }] },
        });
      }
      order.status = 'in_review';
      order.review_started_at = '2026-12-10T10:00:00Z';
      saved = mismatched;
      return route.fulfill({ status: 200, headers, json: order });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return bodies;
}

async function confirmSubmit(page: Page) {
  await page.getByRole('button', { name: 'Submit for review' }).click();
  await page
    .getByRole('dialog', { name: 'Submit the work for review?' })
    .getByRole('button', { name: 'Submit for review' })
    .click();
}

test('the provider submits with the publication link', async ({ page }) => {
  const bodies = await mockApi(page, { viewer: 'provider', status: 'in_progress' });
  await page.goto(`/orders/${ORDER_ID}`);

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
  await page.getByLabel('Where was the ad published? (optional)').fill(` ${matched.url} `);
  await confirmSubmit(page);

  await expect(page.locator('.order-state')).toHaveText('In review');
  expect(bodies).toEqual([{ publication_url: matched.url }]);
  const panel = page.getByRole('region', { name: 'Publication' });
  await expect(panel.getByRole('link', { name: matched.url })).toHaveAttribute(
    'rel',
    'noopener noreferrer nofollow',
  );
});

test('the link is optional', async ({ page }) => {
  const bodies = await mockApi(page, { viewer: 'provider', status: 'in_progress' });
  await page.goto(`/orders/${ORDER_ID}`);

  await confirmSubmit(page);

  await expect(page.locator('.order-state')).toHaveText('In review');
  expect(bodies).toEqual([{}]);
});

test('a link that cannot be checked is explained before sending', async ({ page }) => {
  const bodies = await mockApi(page, { viewer: 'provider', status: 'in_progress' });
  await page.goto(`/orders/${ORDER_ID}`);

  const field = page.getByLabel('Where was the ad published? (optional)');
  for (const bad of ['example.com/page', 'ftp://example.com/a', 'https://example.com:8443/a']) {
    await field.fill(bad);
    await page.getByRole('button', { name: 'Submit for review' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
  expect(bodies).toEqual([]);
});

test('the customer sees warnings and can still accept', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', status: 'in_review', publication: mismatched });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = page.getByRole('region', { name: 'Publication' });
  await expect(panel.getByRole('status')).toContainText('Check before you accept');
  await expect(panel.getByText('The page answered with an error.')).toBeVisible();
  await expect(panel.getByText(/not on a website the provider has verified/)).toBeVisible();
  await expect(panel.getByText(/only a warning/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Accept work' })).toBeEnabled();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a link that passed both checks shows no warning', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', status: 'in_review', publication: matched });
  await page.goto(`/orders/${ORDER_ID}`);

  const panel = page.getByRole('region', { name: 'Publication' });
  await expect(panel.getByRole('status')).toContainText('matches a website the provider verified');
  await expect(panel.getByText('Check before you accept')).toHaveCount(0);
});

test('an order without a link shows no publication panel', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', status: 'in_review' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByRole('button', { name: 'Accept work' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Publication' })).toHaveCount(0);
});

test('the layout fits a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await mockApi(page, {
    viewer: 'customer',
    status: 'in_review',
    publication: { ...mismatched, url: `https://blog.example.com/${'a'.repeat(120)}` },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByRole('region', { name: 'Publication' })).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(320);
});
