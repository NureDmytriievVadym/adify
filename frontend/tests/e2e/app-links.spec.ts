import { chatHref, orderHref } from '#lib/routing/record-paths.ts';
import { expect, test, type Page } from '@playwright/test';
import { ANDROID_PACKAGE } from '#lib/links/asset-links.ts';
import { TEST_ANDROID_CERTS } from '../../playwright.config.ts';

// ADY-063: Android App Links. Android verifies the app against assetlinks.json; with the app
// not installed, the same email and chat links open these pages and lead back after sign-in.

const ORDER_ID = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
const CHAT_ID = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';

const account = {
  id: '1',
  display_name: 'Olena Koval',
  email: 'olena@example.com',
  phone: '+380671234567',
  role: 'customer',
  status: 'active',
  email_verified: true,
  phone_verified: true,
};

// The preview runs without the API; credentialed CORS needs the exact origin echoed back.
async function mockApi(page: Page) {
  let signedIn = false;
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
    if (path.endsWith('/auth/sign-in')) signedIn = true;
    if (path.endsWith('/auth/sign-in') || path.endsWith('/auth/refresh')) {
      if (!signedIn) return route.fulfill({ status: 401, headers, json: { detail: [] } });
      const tokens = { access_token: 'token', token_type: 'bearer', expires_in: 900, account };
      return route.fulfill({ status: 200, headers, json: tokens });
    }
    // The pages under test only need to load; what they show is covered elsewhere.
    return route.fulfill({ status: 404, headers, json: { detail: 'Not found' } });
  });
}

// Playwright starts the preview with TEST_ANDROID_CERTS in ADIFY_ANDROID_CERT_SHA256. Outside CI
// it reuses a preview that is already running, which may have been started without them; the
// statement check is then skipped. Stop that preview, or start it with the variable, to run it.
test('assetlinks.json names the Android app and its signing certificates', async ({ request }) => {
  const response = await request.get('/.well-known/assetlinks.json', { maxRedirects: 0 });

  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toMatch(/^application\/json/);
  const statements: unknown = await response.json();
  expect(Array.isArray(statements)).toBe(true);
  test.skip(
    !process.env.CI && (statements as unknown[]).length === 0,
    'The reused preview server has no ADIFY_ANDROID_CERT_SHA256; see the comment above.',
  );
  expect(statements).toEqual([
    {
      relation: ['delegate_permission/common.handle_all_urls'],
      target: {
        namespace: 'android_app',
        package_name: ANDROID_PACKAGE,
        // The second fingerprint is configured without colons and in lower case.
        sha256_cert_fingerprints: TEST_ANDROID_CERTS,
      },
    },
  ]);
});

test('a dispute email link opened signed out returns to the order', async ({ page }) => {
  await mockApi(page);
  const orderPath = orderHref(ORDER_ID);
  await page.goto(orderPath);

  await expect(page.getByText('Sign in to see this order.')).toBeVisible();
  const signIn = page.getByRole('main').getByRole('link', { name: 'Sign in' });
  await expect(signIn).toHaveAttribute('href', `/sign-in?next=${encodeURIComponent(orderPath)}`);
  await signIn.click();

  await page.getByLabel('Email address').fill('olena@example.com');
  await page.getByLabel('Password').fill('secret123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(orderPath);
});

test('the email form of an order link, with a full UUID, returns there too', async ({ page }) => {
  await mockApi(page);
  await page.goto(`/orders/${ORDER_ID}?from=email`);

  const signIn = page.getByRole('main').getByRole('link', { name: 'Sign in' });
  await expect(signIn).toHaveAttribute(
    'href',
    `/sign-in?next=${encodeURIComponent(`/orders/${ORDER_ID}?from=email`)}`,
  );
});

test('a chat link opened signed out returns to the chat', async ({ page }) => {
  await mockApi(page);
  const chatPath = chatHref(CHAT_ID);
  await page.goto(chatPath);

  await expect(page.getByText('Sign in to open this chat.')).toBeVisible();
  const signIn = page.getByRole('main').getByRole('link', { name: 'Sign in' });
  await expect(signIn).toHaveAttribute('href', `/sign-in?next=${encodeURIComponent(chatPath)}`);
  await signIn.click();

  await page.getByLabel('Email address').fill('olena@example.com');
  await page.getByLabel('Password').fill('secret123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(chatPath);
});
