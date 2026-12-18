import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-032 (FR-054): a moderator decides a dispute with a written reason: release the money to
// the provider, refund the customer, split it, or ask both participants for more evidence.

const ORDER_ID = '7d2f1d0e-5c3a-4a53-9f37-1d2f5b8c9a97';
const LISTING_ID = '0b6f1d0e-5c3a-4a53-9f37-1d2f5b8c9a11';
const NEW_DUE = '2026-12-21T09:00:00Z';
const REQUEST = 'Send the publisher’s statistics for the whole week.';
const REASON = 'The banner ran for 5 of the 7 agreed days.';

const customer = {
  id: '1',
  display_name: 'Olena Koval',
  role: 'customer' as const,
};
const provider = {
  id: '2',
  display_name: 'Digital Daily',
  role: 'provider' as const,
};
const moderator = {
  id: '9',
  display_name: 'Mira Moderator',
  role: 'moderator' as const,
};

type Viewer = typeof customer | typeof provider | typeof moderator;
type Outcome = 'full_release' | 'full_refund' | 'split';

interface State {
  outcome: Outcome | null;
  refund: string | null;
  note: string | null;
  periodOpen: boolean;
  dueAt: string;
  requests: { id: string; note: string; created_at: string; due_at: string }[];
  evidence: object[];
}

interface Options {
  viewer?: Viewer;
  state?: Partial<State>;
}

test.use({ timezoneId: 'Europe/Kyiv' });

const SPLIT_REFUND: Record<number, string> = { 70: '900.00' };

async function mockApi(page: Page, { viewer = moderator, state: initial = {} }: Options = {}) {
  const sent: { path: string; body: string }[] = [];
  const state: State = {
    outcome: null,
    refund: null,
    note: null,
    periodOpen: false,
    dueAt: '2026-12-15T12:34:00Z',
    requests: [],
    evidence: [],
    ...initial,
  };
  const share = () => (state.refund === null ? null : (3000 - Number(state.refund)).toFixed(2));
  const dispute = () => ({
    id: 'd1',
    opened_by: customer,
    explanation: 'The banner was taken down two days early.',
    files: [],
    created_at: '2026-12-10T12:34:00Z',
    evidence_due_at: state.dueAt,
    evidence_period_open: state.periodOpen,
    counter_evidence: state.evidence,
    evidence_requests: state.requests,
    resolved_at: state.outcome ? '2026-12-16T08:00:00Z' : null,
    resolution_note: state.note,
    outcome: state.outcome,
    refund_uah: state.refund,
    provider_share_uah: share(),
  });
  const disputedOrder = () => ({
    id: ORDER_ID,
    listing_title: 'Homepage leaderboard on Digital Daily',
    status: state.outcome ? 'done' : 'disputed',
    price_uah: '3000.00',
    commission_percent: '10.00',
    details: 'Homepage banner for seven days.',
    customer,
    provider,
    created_at: '2026-12-01T10:00:00Z',
    work_started_at: '2026-12-02T10:00:00Z',
  });
  const order = () => {
    const kept = Number(share() ?? 3000);
    const fee = state.outcome === 'full_refund' ? 0 : Math.round(kept * 10) / 100;
    return {
      ...disputedOrder(),
      listing: {
        id: LISTING_ID,
        title: 'Homepage leaderboard on Digital Daily',
        type: 'offer',
      },
      platform_fee_uah: fee.toFixed(2),
      provider_payout_uah: (state.outcome === 'full_refund' ? 0 : kept - fee).toFixed(2),
      deadline: null,
      stages: [],
      evidence: state.evidence,
      change_requests: [],
      creatives: [],
      creative_replacements: [],
      creative_upload_allowed: false,
      requirements: {
        listing_type: 'offer',
        category: 'sponsored-articles',
        has_requirements: false,
        specs: [],
        requires_creatives: false,
      },
      destination_url: null,
      tracking_url: null,
      destination_editable: false,
      chat_id: null,
      is_listing_owner: false,
      paid_at: '2026-12-01T10:05:00Z',
      start_deadline: null,
      work_start_blocker: null,
      canceled_at: null,
      cancel_reason: null,
      review_started_at: null,
      completed_at: state.outcome ? '2026-12-16T08:00:00Z' : null,
      payout: null,
      funds_frozen: false,
      dispute_outcome: state.outcome,
      dispute_refund_uah: state.refund,
      refunds:
        state.outcome === 'split'
          ? [
              {
                id: 'r1',
                kind: 'charge_refund',
                status: 'pending',
                reason: 'dispute_refund',
                amount_uah: state.refund,
                card: null,
                failure_reason: null,
                created_at: '2026-12-16T08:00:00Z',
                completed_at: null,
              },
            ]
          : [],
      price_changes: [],
    };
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
    const json = (body: unknown, code = 200) =>
      route.fulfill({ status: code, headers, json: body });
    if (path.endsWith('/auth/refresh')) {
      return json({
        access_token: 'token',
        token_type: 'bearer',
        expires_in: 900,
        account: {
          ...viewer,
          email: 'me@example.com',
          phone: '+380671234567',
          status: 'active',
          email_verified: true,
          phone_verified: true,
        },
      });
    }
    const body = request.postData() ?? '';
    if (path.endsWith(`/orders/${ORDER_ID}/dispute/resolve`)) {
      sent.push({ path, body });
      const decision = JSON.parse(body) as {
        outcome: Outcome;
        note: string;
        provider_percent?: number;
      };
      state.outcome = decision.outcome;
      state.note = decision.note;
      state.refund =
        decision.outcome === 'full_release'
          ? '0.00'
          : decision.outcome === 'full_refund'
            ? '3000.00'
            : SPLIT_REFUND[decision.provider_percent ?? 0];
      return json({
        order_id: ORDER_ID,
        status: 'done',
        dispute_outcome: state.outcome,
        refund_uah: state.refund,
        provider_share_uah: share(),
        refunds: [],
      });
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute/evidence-request`)) {
      sent.push({ path, body });
      state.periodOpen = true;
      state.dueAt = NEW_DUE;
      state.requests.push({
        id: 'q1',
        note: JSON.parse(body).note,
        created_at: '2026-12-16T09:00:00Z',
        due_at: NEW_DUE,
      });
      return json(dispute());
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute/counter-evidence`)) {
      sent.push({ path, body });
      state.evidence.push({
        id: `e${state.evidence.length + 1}`,
        author: viewer,
        note: 'Statistics from the publisher attached.',
        files: [],
        created_at: '2026-12-17T09:00:00Z',
      });
      return json(dispute(), 201);
    }
    if (path.endsWith(`/orders/${ORDER_ID}/dispute`)) return json(dispute());
    if (path.endsWith(`/orders/${ORDER_ID}`)) return json(order());
    if (path.endsWith(`/moderation/disputes/${ORDER_ID}`)) {
      return json({
        order: disputedOrder(),
        dispute: dispute(),
        evidence: state.evidence,
      });
    }
    return json({ detail: [] }, 404);
  });
  return sent;
}

async function axe(page: Page) {
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
}

const reason = (page: Page) => page.getByLabel('Reason for the decision');
const dialog = (page: Page) => page.getByRole('dialog');

async function decideAs(page: Page, option: RegExp, button: string) {
  await page.getByRole('radio', { name: option }).check();
  await reason(page).fill(REASON);
  await page.getByRole('button', { name: button }).click();
}

// Dispute A: a full release.

test('a moderator releases the money to the provider', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await expect(page.getByRole('radio', { name: /Release to the provider/ })).toHaveAccessibleName(
    /The provider is paid 2,700 UAH after the 10% fee/,
  );
  await axe(page);
  await decideAs(page, /Release to the provider/, 'Release to the provider');
  await expect(dialog(page)).toContainText('Release the money to the provider?');
  await expect(dialog(page)).toContainText('is paid 2,700 UAH after the 10% fee');
  await dialog(page).getByRole('button', { name: 'Release to the provider' }).click();

  const resolved = page.getByRole('status');
  await expect(resolved).toContainText('Resolved on December 16, 2026');
  await expect(resolved).toContainText(': the provider keeps the full price of 3,000 UAH.');
  await expect(page.getByText(REASON)).toBeVisible();
  expect(sent.map((item) => JSON.parse(item.body))).toEqual([
    { outcome: 'full_release', note: REASON },
  ]);
});

// Dispute B: a full refund.

test('a moderator refunds the customer in full', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await decideAs(page, /Refund the customer in full/, 'Refund in full');
  await expect(dialog(page)).toContainText('3,000 UAH, to the customer’s card');
  await dialog(page).getByRole('button', { name: 'Refund in full' }).click();

  await expect(page.getByRole('status')).toContainText(
    'the customer gets a full refund of 3,000 UAH to the card they paid with',
  );
  expect(JSON.parse(sent[0].body)).toEqual({
    outcome: 'full_refund',
    note: REASON,
  });
});

// Dispute C: a 70/30 split.

test('a moderator splits the money 70/30 and sees both parts first', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await page.getByRole('radio', { name: /Split the money/ }).check();
  const percent = page.getByLabel('Provider’s share, %');
  await expect(percent).toHaveValue('70');
  await expect(percent).toHaveAccessibleDescription(
    'The customer gets 900 UAH back. The provider keeps 2,100 UAH and is paid 1,890 UAH after the fee.',
  );
  await axe(page);
  await percent.fill('100');
  await expect(percent).toHaveAccessibleDescription('A whole percent from 1 to 99.');
  await reason(page).fill(REASON);
  await page.getByRole('button', { name: 'Split the money' }).click();
  await expect(page.getByRole('alert')).toHaveText(
    'Give the provider a whole percent from 1 to 99.',
  );
  expect(sent).toEqual([]);

  await percent.fill('70');
  await page.getByRole('button', { name: 'Split the money' }).click();
  await expect(dialog(page)).toContainText('Split 70/30?');
  await expect(dialog(page)).toContainText(
    'Mono returns 900 UAH to the customer’s card, and the provider is paid 1,890 UAH after the fee.',
  );
  await dialog(page).getByRole('button', { name: 'Split the money' }).click();

  await expect(page.getByRole('status')).toContainText(
    'the customer gets 900 UAH back to the card they paid with, and the provider keeps 2,100 UAH',
  );
  expect(JSON.parse(sent[0].body)).toEqual({
    outcome: 'split',
    note: REASON,
    provider_percent: 70,
  });
});

test('both participants see the split and the reason on the order', async ({ page }) => {
  await mockApi(page, {
    viewer: provider,
    state: { outcome: 'split', refund: '900.00', note: REASON },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const dispute = page.getByRole('region', { name: 'Dispute' });
  await expect(dispute).toContainText('A moderator resolved this dispute on December 16, 2026');
  await expect(dispute).toContainText(
    ': the customer gets 900 UAH back to the card they paid with, and the provider keeps 2,100 UAH.',
  );
  await expect(dispute).toContainText(REASON);
  await expect(page.getByRole('region', { name: 'Work', exact: true })).toContainText(
    "Completed by a moderator's decision on the dispute: the customer gets 900 UAH back",
  );
  await expect(page.getByText('after the dispute the customer gets 900 UAH back')).toBeVisible();
  const refund = page.getByRole('region', { name: 'Refund' });
  await expect(refund).toContainText('900 UAH');
  await expect(refund).toContainText(
    "A moderator split the money in the dispute; this is the customer's part of the price.",
  );
  await expect(page.getByText('210 UAH withheld')).toBeVisible();
  await axe(page);
});

// Dispute D: more evidence keeps the order disputed with a new period.

test('a moderator asks for more evidence and waits for the new period', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await page.getByRole('radio', { name: /Ask for more evidence/ }).check();
  await reason(page).fill(REQUEST);
  await page.getByRole('button', { name: 'Ask for more evidence' }).click();
  await expect(dialog(page)).toContainText('The order stays disputed');
  await dialog(page).getByRole('button', { name: 'Ask for more evidence' }).click();

  await expect(page.getByRole('status')).toHaveText(
    'You asked for more evidence. Both participants were notified.',
  );
  const decide = page.getByRole('button', { name: 'Decide' });
  await expect(decide).toBeDisabled();
  await expect(decide).toHaveAccessibleDescription(
    /Both participants can add evidence until December 21, 2026.*You can decide after that\./,
  );
  const requests = page.getByRole('region', {
    name: 'Requests for more evidence',
  });
  await expect(requests).toContainText(REQUEST);
  await expect(requests).toContainText('Answer by December 21, 2026');
  expect(sent.map((item) => item.path)).toEqual([
    `/api/v1/orders/${ORDER_ID}/dispute/evidence-request`,
  ]);
  expect(JSON.parse(sent[0].body)).toEqual({ note: REQUEST });
  await axe(page);
});

test('after the request the participant who opened the dispute adds evidence', async ({ page }) => {
  const sent = await mockApi(page, {
    viewer: customer,
    state: {
      periodOpen: true,
      dueAt: NEW_DUE,
      requests: [
        {
          id: 'q1',
          note: REQUEST,
          created_at: '2026-12-16T09:00:00Z',
          due_at: NEW_DUE,
        },
      ],
    },
  });
  await page.goto(`/orders/${ORDER_ID}`);

  const dispute = page.getByRole('region', { name: 'Dispute' });
  await expect(dispute.getByText('The moderator asked for more evidence')).toBeVisible();
  await expect(dispute).toContainText(REQUEST);
  await expect(dispute.getByText('Both participants can add evidence until')).toContainText(
    'December 21, 2026',
  );
  await page.getByLabel('Your side of the story').fill('Statistics from the publisher attached.');
  await dispute.getByRole('button', { name: 'Add evidence' }).click();

  await expect(dispute.getByRole('status')).toHaveText(
    'Your evidence was added. The moderator will see it.',
  );
  expect(sent.map((item) => item.path)).toEqual([
    `/api/v1/orders/${ORDER_ID}/dispute/counter-evidence`,
  ]);
  await axe(page);
});

// Deciding without a written reason is blocked.

test('a decision without a written reason is blocked', async ({ page }) => {
  const sent = await mockApi(page);
  await page.goto(`/staff/disputes/${ORDER_ID}`);

  await page.getByRole('button', { name: 'Decide' }).click();
  await expect(page.getByRole('alert')).toHaveText('Choose a decision.');
  for (const [option, button] of [
    [/Release to the provider/, 'Release to the provider'],
    [/Split the money/, 'Split the money'],
    [/Ask for more evidence/, 'Ask for more evidence'],
  ] as const) {
    await page.getByRole('radio', { name: option }).check();
    await reason(page).fill('   ');
    await page.getByRole('button', { name: button }).click();
    await expect(page.getByRole('alert')).toHaveText('Explain the decision.');
  }
  await expect(dialog(page)).toBeHidden();
  expect(sent).toEqual([]);
});
