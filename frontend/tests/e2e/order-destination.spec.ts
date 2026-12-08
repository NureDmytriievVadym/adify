import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ORDER_ID = '6c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a96';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

interface Options {
  viewer: 'customer' | 'provider';
  link?: string | null;
  locked?: boolean;
  // Makes the API refuse the next save, as it does for a link it considers invalid.
  reject?: { type: string; msg: string };
}

// Mirrors the API: the tracking link is derived from the saved link on every answer.
const tracking = (link: string) =>
  `${link}${link.includes('?') ? '&' : '?'}utm_source=adify&utm_medium=website-banners&utm_campaign=${ORDER_ID}`;

async function mockApi(page: Page, { viewer, link = null, locked = false, reject }: Options) {
  const me = viewer === 'customer' ? customer : provider;
  const saved: (string | null)[] = [];
  let current = link;

  const order = () => ({
    id: ORDER_ID,
    status: locked ? 'done' : 'awaiting_payment',
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    deadline: null,
    stages: [],
    evidence: [],
    change_requests: [],
    requirements: {
      listing_type: 'offer',
      category: 'website-banners',
      has_requirements: false,
      specs: [],
      requires_creatives: false,
    },
    creatives: [],
    creative_upload_allowed: false,
    destination_url: current,
    tracking_url: current ? tracking(current) : null,
    destination_editable: viewer === 'customer' && !locked,
    listing: { id: LISTING_ID, title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: viewer === 'provider',
    customer,
    provider,
    created_at: '2026-11-10T10:00:00Z',
    paid_at: null,
    start_deadline: null,
    work_started_at: null,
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
    if (path.endsWith(`/orders/${ORDER_ID}/destination-link`)) {
      const body = request.postDataJSON() as { destination_url: string | null };
      saved.push(body.destination_url);
      if (reject) {
        return route.fulfill({
          status: 422,
          headers,
          json: { detail: [{ loc: ['body', 'destination_url'], ...reject }] },
        });
      }
      current = body.destination_url;
      return route.fulfill({ status: 200, headers, json: order() });
    }
    if (path.endsWith(`/orders/${ORDER_ID}`)) {
      return route.fulfill({ status: 200, headers, json: order() });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return saved;
}

test('the customer saves a destination link and gets a tracking link', async ({ page }) => {
  const saved = await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByRole('heading', { name: 'Destination link' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save link' })).toBeDisabled();
  await page.getByLabel('Where should the ad lead?').fill(' https://example.com/landing?ref=a ');
  await page.getByRole('button', { name: 'Save link' }).click();

  await expect(page.locator('.tracking-link')).toHaveText(
    `https://example.com/landing?ref=a&utm_source=adify&utm_medium=website-banners&utm_campaign=${ORDER_ID}`,
  );
  expect(saved).toEqual(['https://example.com/landing?ref=a']);
  await expect(page.getByLabel('Where should the ad lead?')).toHaveValue(
    'https://example.com/landing?ref=a',
  );
  await expect(page.getByRole('button', { name: 'Update link' })).toBeDisabled();
});

test('the tracking link can be copied', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text: string) => ((window as never as { copied: string }).copied = text),
      },
    });
  });
  await mockApi(page, { viewer: 'customer', link: 'https://example.com/' });
  await page.goto(`/orders/${ORDER_ID}`);

  await page.getByRole('button', { name: 'Copy tracking link' }).click();

  await expect(page.getByText('Copied.')).toBeVisible();
  expect(await page.evaluate(() => (window as never as { copied: string }).copied)).toBe(
    tracking('https://example.com/'),
  );
});

test('a link that is not https is explained before it is sent', async ({ page }) => {
  const saved = await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await page.getByLabel('Where should the ad lead?').fill('http://example.com/');
  await page.getByRole('button', { name: 'Save link' }).click();

  await expect(page.getByRole('alert').filter({ hasText: 'https://' })).toHaveText(
    'Enter a link that starts with https://.',
  );
  await expect(page.getByLabel('Where should the ad lead?')).toBeFocused();
  await expect(page.getByLabel('Where should the ad lead?')).toHaveAccessibleDescription(
    /Enter a link that starts with https:\/\//,
  );
  expect(saved).toEqual([]);
});

for (const [link, message] of [
  [`https://example.com/${'a'.repeat(2040)}`, 'The link can be at most 2,048 characters long.'],
  ['https://user:secret@example.com/', 'Enter a valid link, for example https://example.com/page.'],
  ['https://exa mple.com/', 'Enter a valid link, for example https://example.com/page.'],
] as const) {
  test(`rejects the link ${link.slice(0, 32)}…`, async ({ page }) => {
    const saved = await mockApi(page, { viewer: 'customer' });
    await page.goto(`/orders/${ORDER_ID}`);

    await page.getByLabel('Where should the ad lead?').fill(link);
    await page.getByRole('button', { name: 'Save link' }).click();

    await expect(page.locator('#destination-error')).toHaveText(message);
    expect(saved).toEqual([]);
  });
}

test('shows the reason when the API refuses the link', async ({ page }) => {
  await mockApi(page, {
    viewer: 'customer',
    reject: { type: 'destination_locked', msg: 'The destination link cannot be changed now.' },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  await page.getByLabel('Where should the ad lead?').fill('https://example.com/');
  await page.getByRole('button', { name: 'Save link' }).click();

  await expect(page.locator('#destination-error')).toHaveText(
    'The destination link cannot be changed now.',
  );
});

test('the customer removes the link and the tracking link goes with it', async ({ page }) => {
  const saved = await mockApi(page, { viewer: 'customer', link: 'https://example.com/' });
  await page.goto(`/orders/${ORDER_ID}`);
  await expect(page.locator('.tracking-link')).toBeVisible();

  await page.getByRole('button', { name: 'Remove link' }).click();

  await expect(page.locator('.tracking-link')).toHaveCount(0);
  await expect(page.getByLabel('Where should the ad lead?')).toHaveValue('');
  expect(saved).toEqual([null]);
});

test('the provider sees both links but cannot change them', async ({ page }) => {
  await mockApi(page, { viewer: 'provider', link: 'https://example.com/landing' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.getByRole('heading', { name: 'Destination link' })).toBeVisible();
  await expect(page.locator('.destination-value')).toHaveText('https://example.com/landing');
  await expect(page.locator('.tracking-link')).toContainText('utm_source=adify');
  await expect(page.getByLabel('Where should the ad lead?')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Save link' })).toHaveCount(0);
});

test('the provider sees what is missing from the optional order sections', async ({ page }) => {
  await mockApi(page, { viewer: 'provider' });
  await page.goto(`/orders/${ORDER_ID}`);

  const destination = page.getByRole('region', { name: 'Destination link' });
  await expect(destination.getByRole('heading', { name: 'Destination link' })).toBeVisible();
  await expect(destination.getByText('The customer hasn’t added a link')).toBeVisible();
  await expect(destination.getByRole('textbox')).toHaveCount(0);

  const creatives = page.getByRole('region', { name: 'Creatives' });
  await expect(creatives.getByRole('heading', { name: 'Creatives' })).toBeVisible();
  await expect(creatives.getByText('Creatives are optional for this order.')).toBeVisible();
});

test('a finished order shows the link but locks the form', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', link: 'https://example.com/', locked: true });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.locator('.tracking-link')).toBeVisible();
  await expect(page.getByLabel('Where should the ad lead?')).toHaveCount(0);
});

test('the destination section has no accessibility violations', async ({ page }) => {
  await mockApi(page, { viewer: 'customer', link: 'https://example.com/landing' });
  await page.goto(`/orders/${ORDER_ID}`);
  await expect(page.locator('.tracking-link')).toBeVisible();

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});
