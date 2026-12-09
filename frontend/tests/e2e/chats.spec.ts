import { chatHref } from '#lib/routing/record-paths.ts';
import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const CHAT_ID = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';
const OTHER_CHAT = '8c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a98';
const FORBIDDEN_CHAT = '7c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a97';

const chats = [
  {
    id: CHAT_ID,
    listing: {
      id: '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10',
      title: 'Your brand on a design journal',
      type: 'offer',
      status: 'active',
    },
    counterpart: { id: '2', display_name: 'Digital Daily', role: 'provider' },
    created_at: '2026-11-06T10:00:00Z',
  },
  {
    id: OTHER_CHAT,
    listing: null,
    counterpart: { id: '3', display_name: 'Pocket Studio', role: 'provider' },
    created_at: '2026-11-05T10:00:00Z',
  },
];

// The preview runs without the API; credentialed CORS needs the exact origin echoed back.
async function mockApi(
  page: Page,
  signedIn = true,
  reportRequests: unknown[] | null = null,
  unread: { count: number; by_chat: Record<string, number> } = { count: 0, by_chat: {} },
) {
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
            id: '1',
            display_name: 'Olena Koval',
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
    if (path.endsWith('/chats/unread-count')) return route.fulfill({ headers, json: unread });
    if (path.endsWith(`/chats/${CHAT_ID}/read`)) {
      expect(request.postDataJSON()).toEqual({ message_ids: ['new-message'] });
      unread.count -= unread.by_chat[CHAT_ID] ?? 0;
      delete unread.by_chat[CHAT_ID];
      return route.fulfill({ status: 204, headers });
    }
    if (path.endsWith('/api/v1/chats')) return route.fulfill({ status: 200, headers, json: chats });
    if (path.endsWith(`/chats/${FORBIDDEN_CHAT}`)) {
      return route.fulfill({
        status: 403,
        headers,
        json: {
          detail: [
            {
              loc: ['path'],
              msg: 'Only the two participants can open this chat.',
              type: 'not_chat_participant',
            },
          ],
        },
      });
    }
    const match = chats.find((chat) => path.endsWith(`/chats/${chat.id}`));
    if (reportRequests && path.endsWith('/api/v1/reports')) {
      reportRequests.push(request.postDataJSON());
      return route.fulfill({ status: 201, headers, json: { id: 'report-1', status: 'open' } });
    }
    if (reportRequests && match) {
      const messages = [
        ...Array.from({ length: 25 }, (_, index) => ({
          id: `earlier-${index}`,
          author_id: '1',
          text: `Earlier message ${index + 1}`,
          created_at: '2026-11-06T10:00:00Z',
        })),
        {
          id: 'message-1',
          author_id: '2',
          text: 'Pay outside Adify.',
          created_at: '2026-11-06T10:01:00Z',
        },
        {
          id: 'message-2',
          author_id: '1',
          text: 'I prefer paying through Adify.',
          created_at: '2026-11-06T10:02:00Z',
        },
      ];
      return route.fulfill({ status: 200, headers, json: { ...match, messages } });
    }
    if (match) {
      const messages =
        unread.by_chat[match.id] && match.id === CHAT_ID
          ? [
              {
                id: 'new-message',
                author_id: '2',
                text: 'The banner is ready.',
                created_at: '2026-11-06T10:02:00Z',
                unread: true,
              },
            ]
          : [];
      return route.fulfill({ status: 200, headers, json: { ...match, messages } });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
}

test('the chat list shows each conversation and opens it', async ({ page }) => {
  await mockApi(page);
  await page.goto('/');
  await page.getByRole('link', { name: 'Chats', exact: true }).click();

  await expect(page).toHaveURL('/chats');
  await expect(page.getByRole('link', { name: /Digital Daily/ })).toContainText(
    'Provider · Your brand on a design journal',
  );
  await expect(page.getByRole('link', { name: /Pocket Studio/ })).toContainText('Deleted listing');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);

  const detailEndpoint = `**/api/v1/chats/${CHAT_ID}`;
  const { promise: responseReady, resolve: allowResponse } = Promise.withResolvers<void>();
  await page.route(detailEndpoint, async (route) => {
    if (route.request().method() === 'GET') await responseReady;
    await route.fallback();
  });
  const request = page.waitForRequest(detailEndpoint);
  try {
    await page.getByRole('link', { name: /Digital Daily/ }).click();
    await request;
    await expect(page).toHaveURL('/chats');
  } finally {
    allowResponse();
  }

  await expect(page).toHaveURL(chatHref(CHAT_ID));
  await expect(page.getByRole('heading', { name: 'Chat with Digital Daily' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Your brand on a design journal' })).toHaveAttribute(
    'href',
    '/listings/0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10',
  );
  await expect(page.getByText('No messages yet.')).toBeVisible();
});

test('a chat of a deleted listing still opens', async ({ page }) => {
  await mockApi(page);
  await page.goto(`/chats/${OTHER_CHAT}`);

  await expect(page.getByRole('heading', { name: 'Chat with Pocket Studio' })).toBeVisible();
  await expect(page.getByText('The listing was deleted')).toBeVisible();
});

test('navigation and each chat show unread counts until the chat is read', async ({ page }) => {
  const unread = { count: 0, by_chat: {} as Record<string, number> };
  await mockApi(page, true, null, unread);
  const initialCount = page.waitForResponse(
    (response) =>
      response.url().endsWith('/chats/unread-count') && response.request().method() === 'GET',
  );
  await page.goto('/');
  await initialCount;

  unread.count = 3;
  unread.by_chat = { [CHAT_ID]: 1, [OTHER_CHAT]: 2 };
  const chatsLink = page.getByRole('link', { name: 'Chats, 3 unread messages' });
  await expect(chatsLink).toBeVisible({ timeout: 8000 });
  await expect(chatsLink).toHaveText('Chats 3');
  await chatsLink.click();
  const firstChat = page.getByRole('link', { name: /Digital Daily.*1 unread message/ });
  const otherChat = page.getByRole('link', { name: /Pocket Studio.*2 unread messages/ });
  await expect(firstChat.locator('.unread-badge')).toHaveText('1');
  await expect(otherChat.locator('.unread-badge')).toHaveText('2');
  await firstChat.click();
  await expect(page.getByText('The banner is ready.')).toBeVisible();
  await page.getByRole('link', { name: 'Chats, 2 unread messages' }).click();
  await expect(
    page.getByRole('link', { name: /Digital Daily/ }).locator('.unread-badge'),
  ).toHaveCount(0);
  await expect(otherChat.locator('.unread-badge')).toHaveText('2');
});

test('a participant can report a specific message to moderation', async ({ page }) => {
  const reportRequests: unknown[] = [];
  await mockApi(page, true, reportRequests);
  await page.goto(chatHref(CHAT_ID));

  await expect(page.getByText('Pay outside Adify.')).toBeVisible();
  const ownMessage = page
    .getByRole('listitem')
    .filter({ hasText: 'I prefer paying through Adify.' });
  await expect(ownMessage).toBeVisible();
  await expect(ownMessage.getByRole('button', { name: 'Report message' })).toHaveCount(0);
  const otherMessage = page.getByRole('listitem').filter({ hasText: 'Pay outside Adify.' });
  const history = page.getByRole('log', { name: 'Messages' });
  const composer = page.getByRole('textbox', { name: 'Message' });
  const orders = page.getByRole('region', { name: 'Orders' });
  expect(
    await history.evaluate((element) => element.scrollHeight - element.clientHeight),
  ).toBeGreaterThan(0);
  await expect
    .poll(() =>
      history.evaluate(
        (element) => element.scrollHeight - element.clientHeight - element.scrollTop,
      ),
    )
    .toBeLessThanOrEqual(2);
  const chatBounds = (await history.boundingBox())!;
  const ordersBounds = (await orders.boundingBox())!;
  expect(ordersBounds.x + ordersBounds.width).toBeLessThan(chatBounds.x);
  expect((await otherMessage.boundingBox())!.x).toBeLessThan((await ownMessage.boundingBox())!.x);
  const composerBounds = await composer.boundingBox();
  await history.evaluate((element) => (element.scrollTop = 0));
  expect(await orders.boundingBox()).toEqual(ordersBounds);
  expect(await composer.boundingBox()).toEqual(composerBounds);
  await history.evaluate((element) => (element.scrollTop = element.scrollHeight));
  const reportButton = otherMessage.getByRole('button', { name: 'Report message' });
  await reportButton.click();
  const dialog = page.getByRole('dialog', { name: 'Report message' });
  const submit = dialog.getByRole('button', { name: 'Submit report' });
  await expect(submit).toBeDisabled();
  const reason = dialog.getByLabel('Reason');
  await expect(reason.getByRole('option', { name: 'Harassment', exact: true })).toHaveCount(1);
  await reason.selectOption({ label: 'Spam' });
  await dialog.getByLabel('Description').fill('Unsolicited payment request.');
  await submit.click();

  await expect(dialog.getByRole('status')).toHaveText('Your report was sent to moderation.');
  expect(reportRequests).toEqual([
    {
      target_type: 'message',
      target_id: 'message-1',
      reason: 'spam',
      description: 'Unsolicited payment request.',
    },
  ]);
  await dialog.getByRole('button', { name: 'Close' }).click();
  await expect(dialog).toBeHidden();
  await expect(reportButton).toBeFocused();

  await page.setViewportSize({ width: 390, height: 844 });
  const narrowOrders = (await orders.boundingBox())!;
  expect(narrowOrders.y + narrowOrders.height).toBeLessThan((await history.boundingBox())!.y);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBe(0);
});

test('only participants can open a chat', async ({ page }) => {
  await mockApi(page);
  await page.goto(chatHref(FORBIDDEN_CHAT));

  await expect(page.getByRole('alert')).toHaveText('Only the two participants can open this chat.');
});

test('attachments can be sent on their own and incoming messages appear automatically', async ({
  page,
}) => {
  await mockApi(page);
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64',
  );
  const uploads = [
    { id: 'image-1', filename: 'picture.png', content_type: 'image/png', size: png.length },
    { id: 'file-1', filename: 'brief.txt', content_type: 'application/octet-stream', size: 5 },
  ];
  const sent = {
    id: 'sent',
    author_id: '1',
    text: '',
    created_at: '2026-11-06T10:00:00Z',
    attachments: uploads,
  };
  const incoming = {
    id: 'received',
    author_id: '2',
    text: 'Thanks for the attachments.',
    created_at: '2026-11-06T10:01:00Z',
  };
  let uploaded = false;
  await page.route(`**/api/v1/chats/${CHAT_ID}/**`, async (route) => {
    const request = route.request();
    const headers = {
      'access-control-allow-origin': (await request.headerValue('origin')) ?? '*',
      'access-control-allow-headers': '*',
      'access-control-allow-methods': '*',
    };
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/messages/with-attachments')) {
      expect(request.postData()).toContain('filename="picture.png"');
      expect(request.postData()).toContain('filename="brief.txt"');
      uploaded = true;
      return route.fulfill({ status: 201, headers, json: sent });
    }
    if (path.endsWith('/attachments/image-1')) {
      return route.fulfill({ headers, contentType: 'image/png', body: png });
    }
    if (path.endsWith('/attachments/file-1')) {
      return route.fulfill({ headers, contentType: 'application/octet-stream', body: 'brief' });
    }
    if (path.endsWith('/messages')) {
      return route.fulfill({ headers, json: uploaded ? [sent, incoming] : [] });
    }
    return route.fallback();
  });

  await page.goto(chatHref(CHAT_ID));
  await expect(page.getByRole('button', { name: 'Refresh messages' })).toHaveCount(0);
  const imageChooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Attach image' }).click();
  await (await imageChooser).setFiles({ name: 'picture.png', mimeType: 'image/png', buffer: png });
  const fileChooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Attach file' }).click();
  await (
    await fileChooser
  ).setFiles({ name: 'brief.txt', mimeType: 'text/plain', buffer: Buffer.from('brief') });
  await expect(page.getByRole('button', { name: 'Remove picture.png' })).toBeVisible();
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByRole('button', { name: 'Remove picture.png' })).toHaveCount(0);
  const preview = page.getByRole('button', { name: 'Download picture.png' }).locator('img');
  await expect(preview).toBeVisible();
  await expect.poll(() => preview.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1);
  expect((await preview.boundingBox())!.width).toBeGreaterThan(100);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download brief.txt' }).click();
  expect((await download).suggestedFilename()).toBe('brief.txt');
  await expect(page.getByText(incoming.text)).toBeVisible({ timeout: 8000 });
});

test('guests are asked to sign in to see chats', async ({ page }) => {
  await mockApi(page, false);
  await page.goto('/chats');

  await expect(page.getByText('Sign in to see your chats.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Chats', exact: true })).toHaveCount(0);
});
