import { expect, test, type Page } from '@playwright/test';
import type { ReportEntry, ReportPerson, ReportTransition } from '#lib/moderation/api.ts';

const listingId = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a10';
const provider = {
  id: 'provider-id',
  display_name: 'Digital Daily',
  public_slug: null,
  role: 'provider',
} satisfies ReportPerson;
const listing = {
  id: listingId,
  type: 'offer',
  category: 'website-banners',
  title: 'Your brand on a design journal',
  description: 'Display advertising on an independent design journal.',
  price_uah: '3500.00',
  delivery_days: 5,
  specs: [],
  audience: null,
  owner: provider,
  attachments: [],
  status: 'active',
  expiry_date: null,
};

const reporter = {
  id: 'customer-id',
  display_name: 'Olena',
  public_slug: 'olena',
  role: 'customer',
} satisfies ReportPerson;
const listingReport: ReportEntry = {
  id: 'report-id',
  target_type: 'listing',
  reason: 'spam',
  status: 'open',
  description: 'Spam report',
  target_id: listingId,
  target_title: listing.title,
  target_text: listing.description,
  created_at: '2026-11-14T12:00:00Z',
  reporter,
  reported_user: provider,
  reported_user_id: provider.id,
  review_rating: null,
  review_profile_id: null,
  target_removed: false,
  dismissal_reason: null,
  resolution_details: null,
};
const messageReport: ReportEntry = {
  ...listingReport,
  id: 'message-report',
  reason: 'harassment',
  target_type: 'message',
  target_id: 'reported-message',
  target_title: null,
  target_text: 'Reported conversation text',
  description: 'Full message report',
};

async function mockModeration(
  page: Page,
  { signInRequired = false, extraReports = false, listingSummary = false, noReports = false } = {},
) {
  const calls: string[][] = [];
  let signedIn = !signInRequired;
  let listingRemoved = false;
  const transitions = new Map<string, ReportTransition>();
  function reportState(report: ReportEntry): ReportEntry {
    const transition = transitions.get(report.id);
    const removed = listingRemoved && report.target_type === 'listing';
    return {
      ...report,
      status: transition?.status ?? report.status,
      dismissal_reason: transition?.status === 'dismissed' ? transition.reason : null,
      resolution_details:
        transition?.status === 'resolved'
          ? transition.resolution_details
          : report.resolution_details,
      target_removed: removed,
    };
  }
  const reports = noReports ? [] : [listingReport];
  if (listingSummary) {
    reports.push(
      { ...listingReport, id: 'resolved-report', status: 'resolved' },
      {
        ...listingReport,
        id: 'unrelated-report',
        target_id: 'another-listing',
        status: 'resolved',
      },
    );
  }
  if (extraReports) {
    reports.push({ ...listingReport, id: 'second-report', reason: 'fraud' }, messageReport);
    for (let index = 0; index < 20; index++) {
      reports.push({ ...messageReport, id: `account-report-${index}`, target_type: 'account' });
    }
  }
  let reviews = ['Olena', 'Iryna', 'Andrii'].map((author, index) => ({
    id: String(index + 1),
    author_id: author,
    author_display_name: author,
    rating: index * 2 + 1,
    text: `Review by ${author}`,
    created_at: '2026-11-14T12:00:00Z',
  }));

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const origin = (await request.headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'authorization, content-type',
      'access-control-allow-methods': 'GET, POST, PATCH, DELETE, OPTIONS',
    };
    const json = (body: unknown) => route.fulfill({ status: 200, headers, json: body });
    const url = new URL(request.url());
    const path = url.pathname.replace('/api/v1', '');

    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    if (path === '/auth/refresh' && !signedIn) return route.fulfill({ status: 401, headers });
    if (path === '/auth/refresh' || path === '/auth/sign-in') {
      signedIn = true;
      return json({
        access_token: 'token',
        expires_in: 900,
        account: {
          id: 'moderator-id',
          display_name: 'Moderator',
          role: 'moderator',
          email_verified: true,
          phone_verified: true,
        },
      });
    }
    if (path === '/listings') {
      return json({ items: listingRemoved ? [] : [listing], total: listingRemoved ? 0 : 1 });
    }
    if (path === `/listings/${listingId}` && !listingRemoved) return json(listing);
    if (path === '/moderation/reports/queue') {
      const matches = reports
        .map(reportState)
        .filter((report) =>
          (['target_type', 'target_id', 'status', 'reason'] as const).every(
            (name) => !url.searchParams.has(name) || report[name] === url.searchParams.get(name),
          ),
        );
      const offset = Number(url.searchParams.get('offset'));
      const limit = Number(url.searchParams.get('limit'));
      return json({
        items: matches.slice(offset, offset + limit),
        total: matches.length,
        statuses: ['open', 'in_review', 'resolved', 'dismissed'],
      });
    }
    if (path === '/moderation/reports/message-report/chat') {
      return json({
        reported_message_id: 'reported-message',
        participants: [reporter, provider],
        messages: [
          {
            id: 'context',
            author_id: reporter.id,
            text: 'Conversation context',
            created_at: listingReport.created_at,
          },
          {
            id: 'reported-message',
            author_id: provider.id,
            text: messageReport.target_text,
            created_at: listingReport.created_at,
          },
        ],
      });
    }
    if (path.startsWith('/moderation/reports/')) {
      const changing = reports.find((item) => path === `/moderation/reports/${item.id}/status`);
      if (changing && request.method() === 'PATCH') {
        const transition = request.postDataJSON() as ReportTransition;
        transitions.set(changing.id, transition);
        const call = [transition.status, changing.id];
        if (transition.status === 'dismissed') call.push(transition.reason);
        if (transition.status === 'resolved') call.push(transition.resolution_details);
        calls.push(call);
        return route.fulfill({ status: 204, headers });
      }
      const report = reports.find((item) => path === `/moderation/reports/${item.id}`);
      if (report) return json(reportState(report));
    }
    if (path === `/moderation/listings/${listingId}` && request.method() === 'DELETE') {
      calls.push([listingId]);
      listingRemoved = true;
      return route.fulfill({ status: 204, headers });
    }
    if (path.endsWith('/public')) return json(provider);
    if (path === `/accounts/${provider.id}/reviews`) return json(reviews);
    if (path === '/moderation/reviews/remove' && request.method() === 'POST') {
      const { review_ids: ids } = request.postDataJSON() as { review_ids: string[] };
      calls.push(ids);
      // A second moderator removed Iryna's review while this profile was open.
      reviews = reviews.filter((review) => !ids.includes(review.id));
      return json({
        removed_ids: ids.filter((id) => id !== '2'),
        skipped_ids: ids.filter((id) => id === '2'),
      });
    }
    return route.fulfill({ status: 404, headers });
  });

  return calls;
}

test('a dismissal requires a reason and keeps the reported item available', async ({ page }) => {
  const calls = await mockModeration(page);
  await page.goto('/reports/report-id');
  const dismiss = page.getByRole('button', { name: 'Dismiss report' });
  const dialog = page.getByRole('dialog', { name: 'Dismiss report?' });
  await expect(dismiss).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Resolve report' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Remove listing' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'View listing' })).toBeVisible();
  await page.getByRole('button', { name: 'Start review' }).click();
  await expect(page.getByRole('button', { name: 'Remove listing' })).toBeEnabled();
  await dismiss.click();
  const confirm = dialog.getByRole('button', { name: 'Dismiss report' });
  const field = dialog.getByRole('textbox', { name: 'Dismissal reason' });
  await expect(confirm).toBeDisabled();
  await field.fill('  ');
  await expect(confirm).toBeDisabled();
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  expect(calls).toEqual([['in_review', listingReport.id]]);

  await dismiss.click();
  const reason = 'The report does not show a violation.';
  await field.fill(reason);
  await confirm.click();
  await expect(page.getByText('Dismissed', { exact: true })).toBeVisible();
  await expect(page.getByText(reason, { exact: true })).toBeVisible();
  await expect(dismiss).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Remove listing' })).toBeDisabled();
  await expect(page.getByRole('link', { name: 'View listing' })).toBeVisible();

  await page.getByRole('link', { name: 'Back to reports' }).click();
  await page.getByRole('combobox', { name: 'Status' }).selectOption('dismissed');
  await expect(page.getByRole('cell', { name: 'Dismissed' })).toBeVisible();
  expect(calls).toEqual([
    ['in_review', listingReport.id],
    ['dismissed', listingReport.id, reason],
  ]);
});

test('a moderator can view reports and must confirm a listing removal', async ({ page }) => {
  const calls = await mockModeration(page, { listingSummary: true });
  await page.goto(`/listings/${listingId}`);
  const remove = page.getByRole('button', { name: 'Remove listing' });
  const dialog = page.getByRole('dialog');
  await expect(remove).toBeVisible();
  await expect(page.getByRole('button', { name: 'Start chat' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Reveal phone number' })).toHaveCount(0);
  const actions = page.getByRole('region', { name: 'Moderation actions' });
  await expect(actions.getByText('1 open report', { exact: true })).toBeVisible();
  await expect(actions.getByRole('table')).toHaveCount(0);
  await actions.getByRole('link', { name: 'View reports (2)' }).click();
  await expect(page).toHaveURL(`/reports?target=listing&target_id=${listingId}`);
  await expect(page.getByRole('heading', { name: 'Reports (2)' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'unrelated-report' })).toHaveCount(0);
  await page.getByRole('combobox', { name: 'Status' }).selectOption('resolved');
  await expect(page.getByRole('cell', { name: 'resolved-report' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'unrelated-report' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Clear listing filter' }).click();
  await expect(page.getByRole('cell', { name: 'unrelated-report' })).toBeVisible();

  await page.goto(`/listings/${listingId}`);
  await remove.click();
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog).toBeHidden();
  expect(calls).toEqual([]);

  await remove.click();
  await dialog.getByRole('button', { name: 'Remove listing' }).click();
  await expect(page).toHaveURL('/listings');
  expect(calls).toEqual([[listingId]]);
});

test('a listing without reports links to the empty filtered queue', async ({ page }) => {
  await mockModeration(page, { noReports: true });
  await page.goto(`/listings/${listingId}`);
  await expect(page.getByText('No reports', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'View reports (0)' }).click();
  await expect(page).toHaveURL(`/reports?target=listing&target_id=${listingId}`);
  await expect(page.getByRole('heading', { name: 'Reports (0)' })).toBeVisible();
  await expect(page.getByText('No reports', { exact: true })).toBeVisible();
});

test('review removal refreshes the rating and handles a stale bulk selection', async ({ page }) => {
  const calls = await mockModeration(page);
  await page.goto(`/profiles/${provider.id}/rating`);
  await expect(page.getByText('Based on 3 reviews')).toBeVisible();
  await expect(page.getByText('3.0 / 5', { exact: true })).toBeVisible();
  const dialog = page.getByRole('dialog');

  await page
    .getByRole('listitem')
    .filter({ hasText: 'Review by Olena' })
    .getByRole('button', { name: 'Remove review' })
    .click();
  await dialog.getByRole('button', { name: 'Remove review' }).click();
  await expect(page.getByText('Based on 2 reviews')).toBeVisible();
  await expect(page.getByText('4.0 / 5', { exact: true })).toBeVisible();

  await page.getByRole('checkbox', { name: 'Select review by Iryna' }).check();
  await page.getByRole('checkbox', { name: 'Select review by Andrii' }).check();
  await expect(page.getByText('2 selected')).toBeVisible();
  await page.getByRole('button', { name: 'Remove selected reviews' }).click();
  await dialog.getByRole('button', { name: 'Remove selected reviews' }).click();
  await expect(page.getByText('No reviews yet.')).toBeVisible();
  await expect(page.getByText('Removed 1 review. 1 review was already unavailable.')).toBeVisible();
  expect(calls).toEqual([['1'], ['2', '3']]);
});

test('moderator sign-in opens a filterable queue and removal keeps related reports', async ({
  page,
}) => {
  const calls = await mockModeration(page, { signInRequired: true, extraReports: true });
  await page.addInitScript(() => {
    let copiedText = '';
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text: string) => {
          copiedText = text;
        },
        readText: async () => copiedText,
      },
    });
  });
  await page.goto('/sign-in?next=%2Fchats');
  await page.getByLabel('Email address').fill('moderator@demo.adify.app');
  await page.getByLabel('Password', { exact: true }).fill('AdifyDemo123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL('/reports');
  const navigation = page.getByRole('navigation', { name: 'Main navigation' });
  await expect(navigation.getByRole('link')).toHaveText([
    'Marketplace',
    'Reports',
    'Moderation panel',
    'Notifications',
    'My account',
  ]);
  await expect(page.getByRole('heading', { name: 'Reports (23)' })).toBeVisible();

  await page.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByText('Page 2 of 2')).toBeVisible();
  await page.getByRole('combobox', { name: 'Target type' }).selectOption('listing');
  await expect(page.getByRole('heading', { name: 'Reports (2)' })).toBeVisible();
  await page.getByRole('combobox', { name: 'Reason' }).selectOption('spam');
  await expect(page.getByRole('heading', { name: 'Reports (1)' })).toBeVisible();
  await page.getByRole('link', { name: 'View report' }).click();
  await expect(page.getByText('Spam report', { exact: true })).toBeVisible();
  const object = page.getByRole('region', { name: 'Reported object' });
  await expect(object.getByText(listingId, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Copy report ID' }).click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe(listingReport.id);
  await object.getByRole('button', { name: 'Copy object ID' }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(listingId);
  const related = page.getByRole('table', { name: 'Related reports (2)' });
  await expect(related.getByRole('columnheader')).toHaveText([
    'Reporter',
    'Reason',
    'Date',
    'Status',
    'Action',
  ]);
  await expect(related.getByText('Spam report')).toHaveCount(0);
  await expect(related.getByRole('row').filter({ hasText: 'Current' })).toHaveCSS(
    'background-color',
    'rgb(233, 230, 224)',
  );
  await expect(page.getByRole('link', { name: 'View report' })).toHaveAttribute(
    'href',
    '/reports/second-report',
  );

  await page.getByRole('button', { name: 'Start review' }).click();
  const violation = page.getByRole('region', { name: 'Reported violation' });
  await expect(violation.getByText('In review')).toBeVisible();
  const remove = page.getByRole('button', { name: 'Remove listing' });
  await remove.click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove listing' }).click();
  await expect(page.getByText('Removed', { exact: true }).first()).toBeVisible();
  await expect(remove).toBeDisabled();
  await expect(page.getByRole('link', { name: 'View listing' })).toHaveCount(0);
  const resolve = violation.getByRole('button', { name: 'Resolve report' });
  const resolution = page.getByRole('dialog', { name: 'Resolve report?' });
  const confirm = resolution.getByRole('button', { name: 'Resolve report' });
  const details = resolution.getByRole('textbox', { name: 'Resolution details' });
  await resolve.click();
  await expect(confirm).toBeDisabled();
  await details.fill('   ');
  await expect(confirm).toBeDisabled();
  await details.fill('x'.repeat(2001));
  await expect(resolution.getByRole('alert')).toHaveText('Enter no more than 2000 characters.');
  await expect(confirm).toBeDisabled();
  await details.fill('x'.repeat(2000));
  await expect(confirm).toBeEnabled();
  await resolution.getByRole('button', { name: 'Cancel' }).click();
  await expect(violation.getByText('In review')).toBeVisible();
  await resolve.click();
  const result = 'The listing was removed for violating the rules.';
  await details.fill(`  ${result}  `);
  await confirm.click();
  await expect(violation.getByText('Resolved')).toBeVisible();
  await expect(violation.getByRole('heading', { name: 'Resolution details' })).toBeVisible();
  await expect(violation.getByText(result, { exact: true })).toBeVisible();
  await expect(resolve).toHaveCount(0);
  expect(calls).toEqual([
    ['in_review', listingReport.id],
    [listingId],
    ['resolved', listingReport.id, result],
  ]);

  await page.getByRole('link', { name: 'Back to reports' }).click();
  await page.getByRole('combobox', { name: 'Status' }).selectOption('resolved');
  await expect(page.getByRole('heading', { name: 'Reports (1)' })).toBeVisible();
  await page.getByRole('combobox', { name: 'Reason' }).selectOption('other');
  await expect(page.getByText('No reports', { exact: true })).toBeVisible();

  await page.goto('/reports/account-report-0');
  await expect(object.getByRole('link', { name: provider.display_name })).toBeVisible();
  await expect(object.getByRole('heading', { name: 'Reported content' })).toHaveCount(0);
});

test('a message report opens only the read-only conversation and highlights the message', async ({
  page,
}) => {
  await mockModeration(page, { extraReports: true });
  await page.goto('/reports/message-report');
  await page.getByRole('link', { name: 'View chat' }).click();
  await expect(page.getByRole('heading', { name: 'Reported conversation' })).toBeVisible();
  await expect(page.getByText('Conversation context', { exact: true })).toBeVisible();
  await expect(page.locator('.reported-message')).toContainText('Reported conversation text');
  await expect(page.getByRole('textbox')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Create order' })).toHaveCount(0);
  await page.goto('/chats');
  await expect(page).toHaveURL('/reports');
});
