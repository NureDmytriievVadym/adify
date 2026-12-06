import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-028: the provider's payout IBAN and the payout of a done order.
const ORDER_ID = '5b0c7d1e-2f3a-4b5c-8d6e-7f8091a2b3c4';

const customer = { id: '1', display_name: 'Olena Koval', role: 'customer' as const };
const provider = { id: '2', display_name: 'Digital Daily', role: 'provider' as const };

interface Options {
  viewer: 'customer' | 'provider';
  payout?: 'scheduled' | 'awaiting_iban' | null;
}

// The preview runs without the API; this mock answers like the payout endpoints of ADY-028.
async function mockApi(page: Page, { viewer, payout = null }: Options) {
  const me = {
    ...(viewer === 'customer' ? customer : provider),
    email: 'me@example.com',
    phone: '+380671234567',
    status: 'active',
    email_verified: true,
    phone_verified: true,
    payout_iban: null as string | null,
  };
  const calls: string[] = [];
  const order = {
    id: ORDER_ID,
    status: 'done',
    details: 'Homepage banner for two weeks.',
    price_uah: '3000.00',
    commission_percent: '10.00',
    platform_fee_uah: '300.00',
    provider_payout_uah: '2700.00',
    deadline: null,
    stages: [],
    evidence: [],
    creatives: [],
    creative_upload_allowed: false,
    destination_url: null,
    tracking_url: null,
    destination_editable: false,
    requirements: {
      listing_type: 'offer',
      category: 'website-banners',
      has_requirements: false,
      specs: [],
      requires_creatives: false,
    },
    listing: { id: 'listing', title: 'Your brand on a design journal', type: 'offer' },
    chat_id: null,
    is_listing_owner: viewer === 'provider',
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    paid_at: '2026-12-01T10:06:00Z',
    start_deadline: null,
    work_started_at: '2026-12-02T09:00:00Z',
    work_start_blocker: null,
    canceled_at: null,
    cancel_reason: null,
    review_started_at: '2026-12-03T15:00:00Z',
    completed_at: '2026-12-04T12:00:00Z',
    payout: payout
      ? {
          status: payout,
          amount_uah: '2700.00',
          platform_fee_uah: '300.00',
          commission_percent: '10.00',
          iban: payout === 'scheduled' ? 'UA57 •••• 6001' : null,
          scheduled_for: payout === 'scheduled' ? '2026-12-08' : null,
          created_at: '2026-12-04T12:00:00Z',
        }
      : null,
    change_requests: [],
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
      return route.fulfill({
        status: 200,
        headers,
        json: { access_token: 'token', token_type: 'bearer', expires_in: 900, account: me },
      });
    }
    if (path.endsWith('/accounts/me/payout-iban')) {
      const { iban } = request.postDataJSON() as { iban: string };
      me.payout_iban = iban;
      return route.fulfill({ status: 200, headers, json: me });
    }
    if (path.endsWith('/accounts/me/verification')) {
      return route.fulfill({ status: 200, headers, json: {} });
    }
    if (path === `/api/v1/orders/${ORDER_ID}`) {
      return route.fulfill({ status: 200, headers, json: order });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return calls;
}

test('the provider saves a payout IBAN only once it is valid', async ({ page }) => {
  const calls = await mockApi(page, { viewer: 'provider' });
  await page.goto('/account');
  const field = page.getByLabel('Payout IBAN');
  const save = page.getByRole('button', { name: 'Save the IBAN' });

  await field.fill('UA12345');
  await save.click();
  await expect(page.locator('#payout-iban-error')).toHaveText(
    'Enter a Ukrainian IBAN: UA and 27 digits, 29 characters in all.',
  );
  await field.fill('UA58 3220 0100 0002 6007 2335 6600 1');
  await save.click();
  await expect(page.locator('#payout-iban-error')).toHaveText(
    'This IBAN has a wrong check digit. Compare it with your bank details.',
  );
  expect(calls).not.toContain('PUT /api/v1/accounts/me/payout-iban');

  await field.fill('ua57 3220 0100 0002 6007 2335 6600 1');
  await save.click();

  await expect(page.getByText('The payout IBAN is saved.')).toBeVisible();
  await expect(page.getByTestId('payout-iban')).toHaveText('UA57 3220 0100 0002 6007 2335 6600 1');
  await expect(page.getByLabel('Change the payout IBAN')).toHaveValue('');
  expect(calls).toContain('PUT /api/v1/accounts/me/payout-iban');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a customer has no payout settings', async ({ page }) => {
  await mockApi(page, { viewer: 'customer' });
  await page.goto('/account');

  await expect(page.getByRole('heading', { name: 'Verification' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Payouts' })).toHaveCount(0);
});

test('the provider sees the scheduled payout of a done order', async ({ page }) => {
  await mockApi(page, { viewer: 'provider', payout: 'scheduled' });
  await page.goto(`/orders/${ORDER_ID}`);

  const payout = page.locator('.payout-details');
  await expect(page.getByRole('heading', { name: 'Payout' })).toBeVisible();
  await expect(payout).toContainText('2,700 UAH');
  await expect(payout).toContainText('10% · 300 UAH');
  await expect(payout).toContainText('UA57 •••• 6001');
  await expect(payout).toContainText('Scheduled for December 8, 2026');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a payout without an IBAN points the provider to the account page', async ({ page }) => {
  await mockApi(page, { viewer: 'provider', payout: 'awaiting_iban' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.locator('.payout-details')).toContainText('Waiting for your payout IBAN');
  await page.getByRole('link', { name: 'your account page' }).click();
  await expect(page).toHaveURL(/\/account#payouts$/);
  await expect(page.getByLabel('Payout IBAN')).toBeVisible();
});

test('the customer does not see the payout', async ({ page }) => {
  await mockApi(page, { viewer: 'customer' });
  await page.goto(`/orders/${ORDER_ID}`);

  await expect(page.locator('.order-state')).toHaveText('Done');
  await expect(page.getByRole('heading', { name: 'Payout' })).toHaveCount(0);
});
