import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '6c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a96';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

const sizeCheck = (passed: boolean) => ({
  name: 'dimensions',
  label: 'Dimensions',
  passed,
  actual: passed ? '728×90 px' : '800×600 px',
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
  accept?: boolean;
  stored?: boolean;
  started?: boolean;
}

async function mockApi(page: Page, { viewer, accept = true, stored, started }: Options) {
  const me = viewer === 'customer' ? customer : provider;
  const creatives: object[] = stored ? [creative] : [];
  const uploads: string[] = [];

  const order = () => ({
    id: ORDER_ID,
    status: started ? 'in_progress' : 'paid',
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
        dimensions: [{ width: 728, height: 90 }],
        max_file_size_kb: 150,
        max_duration_seconds: null,
      },
    },
    creatives,
    creative_upload_allowed: viewer === 'customer' && !started,
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    listing: { id: LISTING_ID, title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: viewer === 'provider',
    customer,
    provider,
    created_at: '2026-11-10T10:00:00Z',
    paid_at: '2026-11-10T10:05:00Z',
    start_deadline: null,
    work_started_at: null,
    work_start_blocker: !started && creatives.length === 0 ? 'No validated creative' : null,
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
      uploads.push(request.postData() ?? '');
      if (accept) creatives.push(creative);
      return route.fulfill({
        status: 200,
        headers,
        json: { accepted: accept, report: [sizeCheck(accept)], order: order() },
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order() });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return uploads;
}

const png = { name: 'banner.png', mimeType: 'image/png', buffer: Buffer.from('89504e47', 'hex') };

test('the customer uploads a valid creative', async ({ page }) => {
  const uploads = await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(
    page.getByText('Work can start only after a creative passes validation.'),
  ).toBeVisible();
  await expect(page.getByText('No validated creative yet.')).toBeVisible();
  await page.getByLabel('Creative file').setInputFiles(png);
  await page.getByLabel('Caption or ad text (optional)').fill('Summer sale');
  await page.getByRole('button', { name: 'Check and upload' }).click();

  await expect(page.getByText('The creative passed validation and was added.')).toBeVisible();
  await expect(page.getByText('Version 1')).toBeVisible();
  await expect(page.getByRole('button', { name: 'banner.png' })).toBeVisible();
  expect(uploads).toHaveLength(1);
  expect(uploads[0]).toContain('Summer sale');
});

test('a rejected creative shows the actual and the allowed value', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', accept: false });
  await page.goto(`/orders/${ORDER_ID}`);

  await page.getByLabel('Creative file').setInputFiles(png);
  await page.getByRole('button', { name: 'Check and upload' }).click();

  await expect(page.getByText('The creative was rejected and not saved.')).toBeVisible();
  await expect(page.getByText('Failed: Dimensions')).toBeVisible();
  await expect(page.getByText('800×600 px, allowed 728×90, 300×250 px')).toBeVisible();
  await expect(page.getByText('No validated creative yet.')).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('asks for a file or a text before sending', async ({ page }) => {
  const uploads = await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await page.getByRole('button', { name: 'Check and upload' }).click();

  await expect(page.getByRole('alert').filter({ hasText: 'Choose a file' })).toBeVisible();
  expect(uploads).toEqual([]);
});

test('the provider sees accepted creatives and their report but cannot upload', async ({
  page,
}) => {
  await mockApi(page, { viewer: 'provider', stored: true });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByRole('button', { name: 'banner.png' })).toBeVisible();
  await page.getByText('Validation report').click();
  await expect(page.getByText('Passed: Dimensions')).toBeVisible();
  await expect(page.getByLabel('Creative file')).toHaveCount(0);
});

test('uploads close once work has started', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', stored: true, started: true });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByText('Version 1')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Check and upload' })).toHaveCount(0);
});
