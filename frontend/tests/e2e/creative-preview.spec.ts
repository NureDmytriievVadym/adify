import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-057 (FR-125): a validated creative is previewed in its placement.

const ORDER_ID = '7d2e9b4a-1c3f-4e8d-9a5b-6f0c2d4e8a11';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

// A 1×1 PNG; the preview takes its size from the creative's measurements.
const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpEXAAAAABJRU5ErkJggg==',
  'base64',
);

interface Options {
  category?: string;
  dimensions?: { width: number; height: number }[];
  file?: { width: number; height: number } | null;
  contentType?: string;
  text?: string | null;
  replaced?: boolean;
  missing?: boolean;
}

async function mockApi(page: Page, options: Options = {}) {
  const {
    category = 'website-banners',
    dimensions = [{ width: 728, height: 90 }],
    file = { width: 728, height: 90 },
    contentType = 'image/png',
    text = null,
    replaced = false,
    missing = false,
  } = options;
  const downloads: (string | null)[] = [];

  const creative = {
    id: 'c1',
    version: 1,
    text,
    filename: file ? 'banner.png' : null,
    content_type: file ? contentType : null,
    size: file ? 2048 : null,
    width: file?.width ?? null,
    height: file?.height ?? null,
    duration_seconds: null,
    report: [],
    url: file ? `/api/v1/orders/${ORDER_ID}/creatives/c1/file` : null,
    created_at: '2026-11-10T11:00:00Z',
    replaced_at: replaced ? '2026-11-12T11:00:00Z' : null,
    replaced_by_version: replaced ? 2 : null,
  };

  const order = {
    id: ORDER_ID,
    status: 'paid',
    details: 'Two weeks of advertising.',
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
      category,
      has_requirements: false,
      specs: [],
      requires_creatives: true,
      preset: { formats: [], dimensions, max_file_size_kb: null, max_duration_seconds: null },
    },
    creatives: [creative],
    creative_upload_allowed: false,
    creative_replacements: [],
    creative_replacement_allowed: false,
    creative_replacement_blocker: null,
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    listing: { id: 'l1', title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: true,
    customer,
    provider,
    created_at: '2026-11-10T10:00:00Z',
    paid_at: '2026-11-10T10:05:00Z',
    start_deadline: null,
    work_started_at: null,
    work_start_blocker: null,
    canceled_at: null,
    cancel_reason: null,
    review_started_at: null,
    completed_at: null,
  };

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const origin = (await request.headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'authorization, content-type',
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
            ...provider,
            email: 'me@example.com',
            phone: '+380671234567',
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path.endsWith('/creatives/c1/file')) {
      downloads.push(await request.headerValue('authorization'));
      if (missing) return route.fulfill({ status: 404, headers, json: { detail: [] } });
      return route.fulfill({ status: 200, headers, contentType: 'image/png', body: PIXEL });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  await page.goto(`/orders/${ORDER_ID}`);
  return downloads;
}

const preview = (page: Page) => page.getByRole('figure', { name: 'Preview of version 1' });
const image = (page: Page) => preview(page).getByRole('img', { name: 'Preview of banner.png' });

test('a banner is shown in a frame of its pixel size', async ({ page }) => {
  const downloads = await mockApi(page);

  await expect(preview(page).getByText('Banner frame, 728×90 px')).toBeVisible();
  await expect(image(page)).toHaveAttribute('src', /^blob:/);
  const box = await image(page).boundingBox();
  expect([box?.width, box?.height]).toEqual([728, 90]);
  expect(downloads).toContain('Bearer token');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a wide banner keeps its size on a narrow screen without widening the page', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await mockApi(page);

  await expect(image(page)).toBeVisible();
  expect((await image(page).boundingBox())?.width).toBe(728);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test('a social media post is shown in a phone with its caption', async ({ page }) => {
  await mockApi(page, {
    category: 'social-media-posts',
    file: { width: 1080, height: 1080 },
    text: 'Summer sale',
  });

  await expect(preview(page).getByText('Social media post on a phone')).toBeVisible();
  await expect(preview(page).getByText('Digital Daily')).toBeVisible();
  await expect(preview(page).getByText('Summer sale')).toBeVisible();
  await expect(image(page)).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a text-only social post is previewed without a file', async ({ page }) => {
  const downloads = await mockApi(page, {
    category: 'social-media-posts',
    file: null,
    text: 'Only words',
  });

  await expect(preview(page).getByText('Only words')).toBeVisible();
  await expect(preview(page).getByRole('img')).toHaveCount(0);
  expect(downloads).toEqual([]);
});

test('an in-app ad is shown on a phone screen', async ({ page }) => {
  await mockApi(page, { category: 'in-app-mobile-ads', file: { width: 320, height: 50 } });

  await expect(preview(page).getByText('In-app ad on a phone, 320×50 px')).toBeVisible();
  await expect(image(page)).toBeVisible();
});

test('a banner without a specified size has no frame', async ({ page }) => {
  await mockApi(page, { dimensions: [] });

  await expect(preview(page).getByText('this order has no frame for it')).toBeVisible();
  await expect(preview(page).getByText('Banner frame')).toHaveCount(0);
});

test('a PDF has no preview', async ({ page }) => {
  const downloads = await mockApi(page, {
    category: 'sponsored-articles',
    contentType: 'application/pdf',
  });

  await expect(page.getByRole('button', { name: 'banner.png' })).toBeVisible();
  await expect(preview(page)).toHaveCount(0);
  expect(downloads).toEqual([]);
});

test('a replaced version is previewed only on request', async ({ page }) => {
  const downloads = await mockApi(page, { replaced: true });

  await expect(page.getByRole('button', { name: 'Show preview' })).toBeVisible();
  expect(downloads).toEqual([]);
  await page.getByRole('button', { name: 'Show preview' }).click();
  await expect(image(page)).toBeVisible();
});

test('says when the file cannot be loaded', async ({ page }) => {
  await mockApi(page, { missing: true });

  await expect(preview(page).getByText('The preview could not be loaded.')).toBeVisible();
});
