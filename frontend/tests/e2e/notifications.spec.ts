import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-044 (COM-003, FR-023, FR-089, FR-102): the notifications page.

const ORDER_ID = '7d1c2b3a-4e5f-4a6b-8c7d-9e0f1a2b3c4d';

const notifications = [
  {
    id: 'n3',
    kind: 'dispute_opened',
    title: 'A dispute was opened on your order',
    body: 'Taras opened a dispute on the order “Homepage banner”. You have 3 business days to add counter-evidence before a moderator decides.',
    link: `/orders/${ORDER_ID}`,
    created_at: '2026-12-08T14:05:00Z',
    email_status: 'sent',
  },
  {
    id: 'n2',
    kind: 'report_dismissed',
    title: 'Your report was dismissed',
    body: 'Thank you for reporting the listing “Cheap followers”. A moderator reviewed it and found no violation of the rules.',
    link: null,
    created_at: '2026-12-07T09:30:00Z',
    email_status: 'failed',
  },
  {
    id: 'n1',
    kind: 'listings_expired',
    title: '2 of your listings have expired',
    body: 'Because the account had not been used for three months, these listings have expired and are no longer shown in the marketplace:\n- Banner slot\n- Newsletter\nPublish a new listing when you are ready to advertise again.',
    link: '/listings/mine',
    created_at: '2026-12-01T08:00:00Z',
    email_status: 'given_up',
  },
];

async function mockApi(page: Page, items: object[], signedIn = true) {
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
      if (!signedIn) return route.fulfill({ status: 401, headers, json: { detail: [] } });
      return route.fulfill({
        status: 200,
        headers,
        json: {
          access_token: 'token',
          token_type: 'bearer',
          expires_in: 900,
          account: {
            id: 'me',
            display_name: 'Olena',
            email: 'olena@example.com',
            phone: '+380671234567',
            role: 'customer',
            status: 'active',
            email_verified: true,
            phone_verified: true,
          },
        },
      });
    }
    if (path.endsWith('/notifications'))
      return route.fulfill({ status: 200, headers, json: items });
    if (path.endsWith('/notifications/reports'))
      return route.fulfill({ status: 200, headers, json: [] });
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
}

test('notifications are listed newest first with their email outcome', async ({ page }) => {
  await mockApi(page, notifications);
  await page.goto('/notifications');

  const items = page.locator('.notification');
  await expect(items).toHaveCount(3);
  await expect(items.getByRole('heading')).toHaveText([
    'A dispute was opened on your order',
    'Your report was dismissed',
    '2 of your listings have expired',
  ]);
  await expect(items.nth(0)).toContainText('Also sent by email');
  await expect(items.nth(1)).toContainText('Email not delivered yet; we will try again');
  await expect(items.nth(0).getByRole('link', { name: 'Open' })).toHaveAttribute(
    'href',
    `/orders/${ORDER_ID}`,
  );
  await expect(items.nth(1).getByRole('link', { name: 'Open' })).toHaveCount(0);
  await expect(items.nth(2)).toContainText('- Banner slot');
  await expect(items.nth(2)).toContainText('Email could not be delivered');

  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('the header links to the notifications page', async ({ page }) => {
  await mockApi(page, notifications);
  await page.goto('/listings');

  const link = page.getByRole('link', { name: 'Notifications', exact: true });
  await expect(link).toHaveCount(1);
  await link.click();

  await expect(page).toHaveURL('/notifications');
  await expect(link).toHaveAttribute('aria-current', 'page');
});

test('an empty list says nothing has happened yet', async ({ page }) => {
  await mockApi(page, []);
  await page.goto('/notifications');

  await expect(page.getByText('No notifications yet.', { exact: false })).toBeVisible();
});

test('guests are asked to sign in', async ({ page }) => {
  await mockApi(page, [], false);
  await page.goto('/notifications');

  await expect(page.getByRole('link', { name: 'Sign in' }).last()).toHaveAttribute(
    'href',
    '/sign-in?next=%2Fnotifications',
  );
});
