import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-040, ADY-041: connect social accounts through OAuth; failures change nothing.
interface Social {
  id: string;
  platform: string;
  platform_name: string;
  handle: string | null;
  display_name: string | null;
  profile_url: string | null;
  verified_at: string;
  created_at: string;
}

const youtube = (name: string, extra: Partial<Social> = {}): Social => ({
  id: `yt-${name}`,
  platform: 'youtube',
  platform_name: 'YouTube',
  handle: `@${name}`,
  display_name: name,
  profile_url: `https://www.youtube.com/@${name}`,
  verified_at: '2026-12-18T10:00:00Z',
  created_at: '2026-12-18T10:00:00Z',
  ...extra,
});

const ALL = [
  ['youtube', 'YouTube'],
  ['twitch', 'Twitch'],
  ['instagram', 'Instagram'],
  ['facebook', 'Facebook'],
  ['discord', 'Discord'],
  ['tiktok', 'TikTok'],
  ['linkedin', 'LinkedIn'],
].map(([key, name]) => ({ key, name }));

interface Options {
  role?: 'customer' | 'provider' | 'moderator';
  accounts?: Social[];
  platforms?: { key: string; name: string }[];
  // What the platform answers on its consent screen: the account allowed, or a cancel.
  consent?: Social | 'cancel';
}

// The preview runs without the API; this mock answers like the endpoints of ADY-040 and
// sends the browser straight back to the callback page instead of a real consent screen.
async function mockApi(
  page: Page,
  { role = 'provider', accounts = [], platforms = ALL, consent }: Options,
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
  let replacing: string | null = null;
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
    const path = new URL(request.url()).pathname.replace(/^.*\/api\/v1/, '');
    calls.push(`${request.method()} ${path}`);
    const base = '/accounts/me/social-accounts';
    if (path === '/auth/refresh') {
      return route.fulfill({
        status: 200,
        headers,
        json: { access_token: 'token', token_type: 'bearer', expires_in: 900, account: me },
      });
    }
    if (path === '/accounts/me/verification' || path === '/accounts/me/websites') {
      return route.fulfill({ status: 200, headers, json: path.endsWith('websites') ? [] : {} });
    }
    if (path === base) return route.fulfill({ status: 200, headers, json: accounts });
    if (path === `${base}/platforms`)
      return route.fulfill({ status: 200, headers, json: platforms });
    if (path === `${base}/connect`) {
      const body = request.postDataJSON() as { platform: string; replace_id: string | null };
      replacing = body.replace_id;
      const back = consent === 'cancel' ? 'error=access_denied' : 'code=granted';
      return route.fulfill({
        status: 200,
        headers,
        json: { authorize_url: `${origin}/account/social/callback?state=signed&${back}` },
      });
    }
    if (path === `${base}/callback`) {
      const body = request.postDataJSON() as { state: string; code: string | null };
      if (consent === 'cancel' || !body.code) {
        return route.fulfill({
          status: 400,
          headers,
          json: {
            detail: [
              {
                loc: ['body'],
                msg: 'Verification unavailable: YouTube did not confirm the account. Nothing on your Adify account changed.',
                type: 'verification_unavailable',
              },
            ],
          },
        });
      }
      const added = consent!;
      const replaced = replacing !== null;
      accounts = [...accounts.filter((item) => item.id !== replacing), added];
      return route.fulfill({ status: 200, headers, json: { account: added, replaced } });
    }
    const match = path.match(/^\/accounts\/me\/social-accounts\/([^/]+)$/);
    if (match && request.method() === 'DELETE') {
      accounts = accounts.filter((item) => item.id !== match[1]);
      return route.fulfill({ status: 204, headers });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return calls;
}

test('a provider connects a YouTube channel and sees an ownership badge', async ({ page }) => {
  const calls = await mockApi(page, { consent: youtube('DigitalDaily') });
  await page.goto('/account');
  const card = page.locator('#social-accounts');
  await expect(card.getByRole('heading', { name: 'Social accounts' })).toBeVisible();
  await expect(card).toContainText('The badge confirms ownership only');
  await expect(card.getByLabel('Connect an account').locator('option')).toHaveText(
    ALL.map((item) => item.name),
  );

  await card.getByRole('button', { name: 'Connect with YouTube' }).click();
  await expect(page).toHaveURL(/\/account#social-accounts$/);
  await expect(card.locator('.social-flash')).toHaveText('DigitalDaily on YouTube is verified.');
  const row = card.getByTestId('social-account');
  await expect(row.getByRole('heading')).toHaveText('YouTube DigitalDaily');
  await expect(row.locator('.verification-badge')).toHaveText('Ownership verified');
  await expect(row).toContainText('@DigitalDaily · Verified on December 18, 2026');
  await expect(row.getByRole('link', { name: 'View on YouTube' })).toHaveAttribute(
    'href',
    'https://www.youtube.com/@DigitalDaily',
  );
  // FR-072: the badge states ownership and nothing about the audience.
  await expect(row).not.toContainText(/subscribers?|\d[\d,.]*\s*views|followers?/i);
  expect(calls).toContain('POST /accounts/me/social-accounts/connect');
  expect(calls).toContain('POST /accounts/me/social-accounts/callback');

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('a second account on the same platform is listed beside the first', async ({ page }) => {
  await mockApi(page, {
    accounts: [youtube('DigitalDaily')],
    consent: youtube('DailyShorts', { handle: null, profile_url: null }),
  });
  await page.goto('/account');
  await page.getByRole('button', { name: 'Connect with YouTube' }).click();
  const rows = page.getByTestId('social-account');
  await expect(rows.getByRole('heading')).toHaveText([
    'YouTube DigitalDaily',
    'YouTube DailyShorts',
  ]);
  await expect(rows.nth(1).getByRole('link')).toHaveCount(0);
});

test('a cancelled consent screen says verification is unavailable', async ({ page }) => {
  await mockApi(page, { accounts: [youtube('DigitalDaily')], consent: 'cancel' });
  await page.goto('/account');
  await page.getByRole('button', { name: 'Connect with YouTube' }).click();

  await expect(page.getByRole('heading', { name: 'Verification unavailable' })).toBeVisible();
  await expect(page.getByRole('alert')).toHaveText(
    'Verification unavailable: YouTube did not confirm the account. Nothing on your Adify account changed.',
  );
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  await page.getByRole('link', { name: 'Back to your account' }).click();
  await expect(page.getByTestId('social-account').getByRole('heading')).toHaveText(
    'YouTube DigitalDaily',
  );
});

test('an account is replaced and another is disconnected', async ({ page }) => {
  const calls = await mockApi(page, {
    accounts: [youtube('OldChannel'), youtube('SecondChannel')],
    consent: youtube('NewChannel'),
  });
  await page.goto('/account');
  const card = page.locator('#social-accounts');

  await card.getByRole('button', { name: 'Disconnect SecondChannel on YouTube' }).click();
  const confirm = card.getByRole('group', { name: 'Disconnect SecondChannel?' });
  await confirm.getByRole('button', { name: 'Keep it' }).click();
  await expect(card.getByTestId('social-account')).toHaveCount(2);
  await card.getByRole('button', { name: 'Disconnect SecondChannel on YouTube' }).click();
  await confirm.getByRole('button', { name: 'Disconnect' }).click();
  await expect(card.locator('.social-flash')).toHaveText(
    'SecondChannel on YouTube is disconnected.',
  );
  expect(calls).toContain('DELETE /accounts/me/social-accounts/yt-SecondChannel');

  await card.getByRole('button', { name: 'Replace OldChannel on YouTube' }).click();
  await expect(card.locator('.social-flash')).toHaveText(
    'NewChannel on YouTube replaced the previous account and is verified.',
  );
  await expect(card.getByTestId('social-account').getByRole('heading')).toHaveText(
    'YouTube NewChannel',
  );
});

test('platforms without an integration are not offered', async ({ page }) => {
  await mockApi(page, { platforms: ALL.filter((item) => item.key !== 'twitch') });
  await page.goto('/account');
  const options = page.getByLabel('Connect an account').locator('option');
  await expect(options).toHaveCount(6);
  expect(await options.allTextContents()).not.toContain('Twitch');
  await page.getByLabel('Connect an account').selectOption('discord');
  await expect(page.getByRole('button', { name: 'Connect with Discord' })).toBeVisible();
});

test('with no integration at all the rest of the account still works', async ({ page }) => {
  await mockApi(page, { platforms: [] });
  await page.goto('/account');
  const card = page.locator('#social-accounts');
  await expect(card).toContainText('Social account verification is unavailable right now.');
  await expect(card.getByLabel('Connect an account')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Websites' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Profile' })).toBeVisible();
});

test('staff accounts have no social accounts section', async ({ page }) => {
  const calls = await mockApi(page, { role: 'moderator' });
  await page.goto('/account');
  await expect(page.getByRole('heading', { name: 'Verification' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Social accounts' })).toHaveCount(0);
  expect(calls).not.toContain('GET /accounts/me/social-accounts');
});
