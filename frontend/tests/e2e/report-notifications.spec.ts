import { expect, test } from '@playwright/test';

test('a reporter can read a dismissal reason from Notifications', async ({ page }) => {
  const reportId = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';
  let readAt: string | null = null;
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const origin = (await request.headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'authorization, content-type',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
    };
    const path = new URL(request.url()).pathname.replace('/api/v1', '');
    const json = (body: unknown) => route.fulfill({ status: 200, headers, json: body });
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    if (path === '/auth/refresh') {
      return json({
        access_token: 'token',
        expires_in: 900,
        account: { id: 'reporter', display_name: 'Reporter', role: 'customer' },
      });
    }
    if (path === '/notifications/unread-count') return json({ count: readAt ? 0 : 1 });
    if (path === '/notifications') {
      return json([
        {
          id: 'general-notice',
          kind: 'listings_expired',
          title: 'Your listing has expired',
          body: 'An inactive listing is no longer in the marketplace.',
          created_at: '2026-12-03T11:00:00Z',
          email_status: 'sent',
          link: '/listings/mine',
        },
      ]);
    }
    if (path === '/notifications/reports') {
      return json([
        {
          report_id: reportId,
          title: 'Your report was dismissed',
          message:
            'We reviewed your report about a listing and dismissed it.\n\nDismissal reason: No violation found.',
          created_at: '2026-12-03T12:00:00Z',
          read_at: readAt,
        },
      ]);
    }
    if (path === `/notifications/${reportId}/read` && request.method() === 'POST') {
      readAt = '2026-12-03T12:01:00Z';
      return route.fulfill({ status: 204, headers });
    }
    return route.fulfill({ status: 404, headers });
  });

  await page.goto('/listings');
  await page.getByRole('link', { name: 'Notifications, 1 unread' }).click();
  await expect(page.getByRole('heading', { name: 'Your report was dismissed' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Your listing has expired' })).toBeVisible();
  await expect(page.getByText(/Dismissal reason: No violation found/)).toBeVisible();
  await page.getByRole('button', { name: 'Mark as read' }).click();
  await expect(page.getByRole('link', { name: 'Notifications', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mark as read' })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Your report was dismissed' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mark as read' })).toHaveCount(0);
});
