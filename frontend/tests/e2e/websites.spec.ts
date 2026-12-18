import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-042: verify a website's domain by publishing a DNS TXT token.
const TOKEN = 'adify-site-verification=6f1c2a9b8e7d4c3b2a1f0e9d8c7b6a5f';

interface Site {
  id: string;
  domain: string;
  status: 'pending' | 'verified';
  txt_record_name: string;
  txt_record_value: string;
  token_expires_at: string;
  token_expired: boolean;
  verified_at: string | null;
  last_checked_at: string | null;
  last_check_result: string | null;
  created_at: string;
}

const site = (domain: string, extra: Partial<Site> = {}): Site => ({
  id: `site-${domain}`,
  domain,
  status: 'pending',
  txt_record_name: domain,
  txt_record_value: TOKEN,
  token_expires_at: '2026-12-23T10:00:00Z',
  token_expired: false,
  verified_at: null,
  last_checked_at: null,
  last_check_result: null,
  created_at: '2026-12-16T10:00:00Z',
  ...extra,
});

interface Options {
  role?: 'customer' | 'provider' | 'moderator';
  websites?: Site[];
  // What the DNS check finds on each click, in order.
  checks?: ('not_found' | 'verified' | 'unavailable')[];
  // ADY-043: the API refuses to remove a website with this message.
  refuseRemoval?: string;
}

// The preview runs without the API; this mock answers like the website endpoints of ADY-042.
async function mockApi(
  page: Page,
  { role = 'provider', websites = [], checks = [], refuseRemoval }: Options,
) {
  const me = {
    id: '2',
    display_name: 'Digital Daily',
    role,
    email: 'me@example.com',
    phone: '+380671234567',
    status: 'active',
    email_verified: true,
    phone_verified: true,
    payout_iban: null,
  };
  const calls: string[] = [];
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
    if (path.endsWith('/accounts/me/verification')) {
      return route.fulfill({ status: 200, headers, json: {} });
    }
    if (path.endsWith('/accounts/me/websites') && request.method() === 'GET') {
      return route.fulfill({ status: 200, headers, json: websites });
    }
    if (path.endsWith('/accounts/me/websites')) {
      const { domain } = request.postDataJSON() as { domain: string };
      if (domain.includes('10.0.0.1')) {
        return route.fulfill({
          status: 422,
          headers,
          json: {
            detail: [{ msg: 'Enter a domain name, not an IP address.', type: 'invalid_domain' }],
          },
        });
      }
      const added = site(domain.replace(/^https?:\/\//, '').replace(/\/.*$/, ''));
      websites.push(added);
      return route.fulfill({ status: 201, headers, json: added });
    }
    const removal = path.match(/\/accounts\/me\/websites\/([^/]+)$/);
    if (removal && request.method() === 'DELETE') {
      if (refuseRemoval) {
        return route.fulfill({
          status: 404,
          headers,
          json: { detail: [{ msg: refuseRemoval, type: 'website_not_found' }] },
        });
      }
      const index = websites.findIndex((item) => item.id === removal[1]);
      if (index >= 0) websites.splice(index, 1);
      return route.fulfill({ status: 204, headers });
    }
    const match = path.match(/\/accounts\/me\/websites\/([^/]+)\/(verify|token)$/);
    if (match) {
      const current = websites.find((item) => item.id === match[1])!;
      if (match[2] === 'token') {
        Object.assign(current, {
          token_expired: false,
          token_expires_at: '2026-12-30T10:00:00Z',
          txt_record_value: `${TOKEN}0`,
        });
        return route.fulfill({ status: 200, headers, json: current });
      }
      const found = checks.shift() ?? 'not_found';
      if (found === 'unavailable') {
        return route.fulfill({
          status: 503,
          headers,
          json: {
            detail: [
              {
                msg: `DNS for ${current.domain} did not answer. Nothing changed; try again in a minute.`,
                type: 'dns_unavailable',
              },
            ],
          },
        });
      }
      Object.assign(current, {
        last_check_result: found,
        last_checked_at: '2026-12-16T10:05:00Z',
        ...(found === 'verified'
          ? { status: 'verified', verified_at: '2026-12-16T10:05:00Z' }
          : {}),
      });
      return route.fulfill({ status: 200, headers, json: current });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return calls;
}

test('a provider adds test.example, finds no record, then verifies it', async ({ page }) => {
  const calls = await mockApi(page, { checks: ['not_found', 'verified'] });
  await page.goto('/account');
  const card = page.locator('#websites');
  await expect(card.getByRole('heading', { name: 'Websites' })).toBeVisible();
  await expect(card).toContainText('confirms control of the domain only');

  await page.getByLabel('Add a website').fill('https://test.example/');
  await page.getByRole('button', { name: 'Add the website' }).click();
  const row = card.getByTestId('website');
  await expect(row.getByRole('heading', { name: 'test.example' })).toBeVisible();
  await expect(row.locator('.verification-badge')).toHaveText('Not verified');
  await expect(row.getByTestId('txt-value')).toHaveText(TOKEN);
  await expect(row).toContainText('valid until December 23, 2026');
  await expect(page.getByLabel('Add a website')).toHaveValue('');

  await row.getByRole('button', { name: 'Verify test.example' }).click();
  await expect(row.getByRole('alert')).toContainText('Record not found.');
  await expect(row.locator('.verification-badge')).toHaveText('Not verified');

  await row.getByRole('button', { name: 'Verify test.example' }).click();
  await expect(row.getByRole('status')).toHaveText('test.example is verified.');
  await expect(row.locator('.verification-badge')).toHaveText('Verified');
  await expect(row).toContainText('Domain control verified on December 16, 2026.');
  await expect(row.getByTestId('txt-value')).toHaveCount(0);
  expect(calls.filter((call) => call.endsWith('/verify'))).toHaveLength(2);

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('an invalid domain and a DNS outage are explained', async ({ page }) => {
  await mockApi(page, { websites: [site('test.example')], checks: ['unavailable'] });
  await page.goto('/account');

  await page.getByRole('button', { name: 'Add the website' }).click();
  await expect(page.locator('#website-domain-error')).toHaveText(
    "Enter your website's domain, such as example.com.",
  );
  await page.getByLabel('Add a website').fill('10.0.0.1');
  await page.getByRole('button', { name: 'Add the website' }).click();
  await expect(page.locator('#website-domain-error')).toHaveText(
    'Enter a domain name, not an IP address.',
  );

  const row = page.getByTestId('website');
  await row.getByRole('button', { name: 'Verify test.example' }).click();
  await expect(row.getByRole('alert')).toHaveText(
    'DNS for test.example did not answer. Nothing changed; try again in a minute.',
  );
  await expect(row.locator('.verification-badge')).toHaveText('Not verified');
});

test('an expired token is replaced before checking', async ({ page }) => {
  const calls = await mockApi(page, {
    websites: [
      site('test.example', { token_expired: true, token_expires_at: '2026-12-09T10:00:00Z' }),
    ],
  });
  await page.goto('/account');
  const row = page.getByTestId('website');
  await expect(row).toContainText('This token expired on December 9, 2026.');
  await expect(row.getByRole('button', { name: 'Verify test.example' })).toHaveCount(0);

  await row.getByRole('button', { name: 'Get a new token' }).click();
  await expect(row.getByRole('status')).toHaveText('A new token is ready. Publish it instead.');
  await expect(row.getByTestId('txt-value')).toHaveText(`${TOKEN}0`);
  expect(calls).toContain('POST /api/v1/accounts/me/websites/site-test.example/token');
});

test('staff accounts have no websites section', async ({ page }) => {
  const calls = await mockApi(page, { role: 'moderator' });
  await page.goto('/account');
  await expect(page.getByRole('heading', { name: 'Verification' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Websites' })).toHaveCount(0);
  expect(calls).not.toContain('GET /api/v1/accounts/me/websites');
});

test('a provider removes a verified website after confirming', async ({ page }) => {
  const calls = await mockApi(page, {
    websites: [
      site('test.example', { status: 'verified', verified_at: '2026-12-16T10:05:00Z' }),
      site('other.example'),
    ],
  });
  await page.goto('/account');
  const card = page.locator('#websites');
  await expect(card.getByTestId('website')).toHaveCount(2);

  await card.getByRole('button', { name: 'Remove test.example' }).click();
  const dialog = page.getByRole('dialog', { name: 'Remove test.example?' });
  await expect(dialog).toContainText('publication link on it will show the customer a warning');
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(card.getByTestId('website')).toHaveCount(2);
  expect(calls.filter((call) => call.startsWith('DELETE'))).toEqual([]);

  await card.getByRole('button', { name: 'Remove test.example' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove website' }).click();

  await expect(card.getByRole('status').filter({ hasText: 'was removed' })).toHaveText(
    'test.example was removed.',
  );
  await expect(card.getByTestId('website')).toHaveCount(1);
  await expect(card.getByRole('heading', { name: 'other.example' })).toBeVisible();
  expect(calls).toContain('DELETE /api/v1/accounts/me/websites/site-test.example');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('an unverified website is removed with its own explanation', async ({ page }) => {
  await mockApi(page, { websites: [site('test.example')] });
  await page.goto('/account');

  await page.getByRole('button', { name: 'Remove test.example' }).click();
  await expect(page.getByRole('dialog')).toContainText('The TXT token for this website stops');
  await page.getByRole('dialog').getByRole('button', { name: 'Remove website' }).click();

  await expect(page.getByTestId('website')).toHaveCount(0);
  await expect(page.getByLabel('Add a website')).toBeVisible();
});

test('a failed removal keeps the website and says why', async ({ page }) => {
  await mockApi(page, {
    websites: [site('test.example')],
    refuseRemoval: 'This website is not connected to you.',
  });
  await page.goto('/account');

  await page.getByRole('button', { name: 'Remove test.example' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove website' }).click();

  const row = page.getByTestId('website');
  await expect(row.getByRole('alert')).toHaveText('This website is not connected to you.');
  await expect(row.getByRole('heading', { name: 'test.example' })).toBeVisible();
});
