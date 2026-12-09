import { expect, test, type Page, type Route } from '@playwright/test';

// The "could not be loaded" alert is for a request that failed. A successful load, a newer
// request that succeeds, or a retry that succeeds must leave no alert behind.

const MESSAGE = 'The listings could not be loaded. Try again in a moment.';

const account = {
  id: '1',
  display_name: 'Olena Koval',
  email: 'olena@example.com',
  phone: '+380671234567',
  role: 'provider',
  status: 'active',
  email_verified: true,
  phone_verified: true,
};

const listing = (id: string, title: string, price: string) => ({
  id,
  type: 'offer',
  category: 'website-banners',
  title,
  description: 'A display banner placement on an independent design journal.',
  price_uah: price,
  delivery_days: 5,
  specs: [],
  audience: null,
  owner: { id: '1', display_name: 'Olena Koval', role: 'provider' },
  attachments: [],
  created_at: '2026-11-01T10:00:00Z',
  status: 'active',
  expiry_date: '2027-12-01',
  expires_at: '2027-12-01T21:59:00Z',
});

const ITEMS = [
  listing('0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10', 'A banner on a design journal', '1200.00'),
  listing('1b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a11', 'A sponsored article', '8000.00'),
];

type Reply = (route: Route, headers: Record<string, string>) => Promise<void>;

const ok: Reply = (route, headers) =>
  route.fulfill({ status: 200, headers, json: { items: ITEMS, total: ITEMS.length } });
const unavailable: Reply = (route, headers) =>
  route.fulfill({ status: 503, headers, json: { detail: [] } });

/** `listings` answers each listings request (public and `/mine`), in the order they arrive. */
async function mockApi(page: Page, listings: Reply) {
  const requests: URL[] = [];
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
    const url = new URL(request.url());
    if (url.pathname.endsWith('/auth/refresh')) {
      return route.fulfill({
        status: 200,
        headers,
        json: { access_token: 'token', token_type: 'bearer', expires_in: 900, account },
      });
    }
    if (/\/listings(\/mine)?$/.test(url.pathname)) {
      requests.push(url);
      return listings(route, headers);
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return requests;
}

test('the marketplace shows no alert when the listings load', async ({ page }) => {
  await mockApi(page, ok);
  await page.goto('/listings');

  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();
  await expect(page.getByText('2 listings')).toBeVisible();
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('the marketplace alert appears on a failure and goes once a retry succeeds', async ({
  page,
}) => {
  let reply = unavailable;
  await mockApi(page, (route, headers) => reply(route, headers));
  await page.goto('/listings');

  await expect(page.getByRole('alert')).toHaveText(MESSAGE);
  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toHaveCount(0);

  reply = ok;
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0);
});

test('an older request that fails late does not replace newer results', async ({ page }) => {
  const { promise: release, resolve: releaseFirst } = Promise.withResolvers<void>();
  const { promise: firstRequest, resolve: markFirstRequest } = Promise.withResolvers<void>();
  let first = true;
  await mockApi(page, async (route, headers) => {
    if (!first) return ok(route, headers);
    first = false;
    markFirstRequest();
    await release;
    // The page has already aborted this request; answering it may fail, which is expected.
    await unavailable(route, headers).catch(() => undefined);
  });
  await page.goto('/listings');
  await firstRequest;
  await expect(page.getByText('Loading listings…')).toBeVisible();

  await page.getByLabel('Sort').selectOption('price_desc');
  await expect(page.getByRole('link', { name: 'A sponsored article', exact: true })).toBeVisible();

  releaseFirst();
  // Give the stale failure time to arrive, then check that it changed nothing.
  await page.waitForTimeout(500);
  await expect(page.getByRole('link', { name: 'A sponsored article', exact: true })).toBeVisible();
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
});

test('typing a search sends one request for the finished term', async ({ page }) => {
  const requests = await mockApi(page, ok);
  await page.goto('/listings');
  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();

  await page.getByLabel('Search listings').pressSequentially('banner', { delay: 40 });
  await expect(page).toHaveURL('/listings?q=banner');
  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();

  const terms = requests.map((url) => url.searchParams.get('q')).filter(Boolean);
  expect(terms).toEqual(['banner']);
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
});

test('the home page shows the latest listings, or a notice when they fail', async ({ page }) => {
  let reply = ok;
  await mockApi(page, (route, headers) => reply(route, headers));
  await page.goto('/');

  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();
  await expect(page.getByText('Fresh listings are unavailable right now.')).toHaveCount(0);

  reply = unavailable;
  await page.reload();
  await expect(page.getByText('Fresh listings are unavailable right now.')).toBeVisible();
});

test('my listings show no alert when they load', async ({ page }) => {
  await mockApi(page, ok);
  await page.goto('/listings/mine');

  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
});

test('my listings alert goes once a retry succeeds', async ({ page }) => {
  let reply = unavailable;
  await mockApi(page, (route, headers) => reply(route, headers));
  await page.goto('/listings/mine');

  await expect(page.getByRole('alert')).toHaveText(MESSAGE);

  reply = ok;
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(
    page.getByRole('link', { name: 'A banner on a design journal', exact: true }),
  ).toBeVisible();
  await expect(page.getByText(MESSAGE)).toHaveCount(0);
});
