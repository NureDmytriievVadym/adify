import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-054 (FR-121, FR-122, FR-116): administrators manage prohibited words and characters.

type Role = 'administrator' | 'provider' | 'customer';

interface Word {
  id: string;
  word: string;
  created_at: string;
}

interface Character {
  id: string;
  character: string;
  code_point: string;
  name: string;
  visible: boolean;
  created_at: string;
}

const CREATED = '2026-12-01T09:00:00Z';
const ZWSP = '​';

const account = (role: Role) => ({
  id: '1',
  display_name: role === 'administrator' ? 'Adify Administrator' : 'Digital Daily',
  email: `${role}@example.com`,
  phone: '+380671234567',
  role,
  status: 'active',
  email_verified: true,
  phone_verified: true,
});

// A small stand-in for the API's checker: whole words in any case, exact characters.
function problems(text: string, words: Word[], characters: Character[], loc: string) {
  const found = [];
  for (const item of characters) {
    if (text.includes(item.character))
      found.push({
        loc: [loc],
        type: 'prohibited_character',
        msg: `Remove the prohibited character ${item.code_point} ${item.name.toUpperCase()}.`,
        match: item.character,
      });
  }
  for (const item of words) {
    if (new RegExp(`(?<![\\p{L}\\p{N}])${item.word}(?![\\p{L}\\p{N}])`, 'iu').test(text))
      found.push({
        loc: [loc],
        type: 'prohibited_word',
        msg: `Remove the prohibited word “${item.word}”.`,
        match: item.word,
      });
  }
  return found;
}

async function mockApi(
  page: Page,
  options: { role?: Role; words?: string[]; characters?: Character[] } = {},
) {
  const { role = 'administrator' } = options;
  const api = {
    words: (options.words ?? ['gambling']).map((word, index) => ({
      id: `w${index + 1}`,
      word,
      created_at: CREATED,
    })) as Word[],
    characters: [...(options.characters ?? [])],
    removed: [] as string[],
    checked: [] as { filename: string | null; body: string }[],
    created: [] as Record<string, unknown>[],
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
    const method = request.method();
    if (method === 'OPTIONS') return route.fulfill({ status: 204, headers });
    const url = new URL(request.url());
    const path = url.pathname;
    const error = (status: number, type: string, msg: string, loc: string[]) =>
      route.fulfill({ status, headers, json: { detail: [{ loc, msg, type }] } });

    if (path.endsWith('/auth/refresh')) {
      return route.fulfill({
        status: 200,
        headers,
        json: {
          access_token: 'token',
          token_type: 'bearer',
          expires_in: 900,
          account: account(role),
        },
      });
    }
    if (path.includes('/admin/validation') && role !== 'administrator') {
      return error(403, 'administrator_required', 'Only administrators can do this.', [
        'header',
        'Authorization',
      ]);
    }
    if (path.endsWith('/admin/validation')) {
      return route.fulfill({
        status: 200,
        headers,
        json: { words: api.words, characters: api.characters },
      });
    }
    if (path.endsWith('/admin/validation/words') && method === 'POST') {
      const word = String((request.postDataJSON() as { word: string }).word)
        .trim()
        .toLowerCase();
      if (api.words.some((item) => item.word === word)) {
        return error(409, 'prohibited_word_exists', `“${word}” is already prohibited.`, [
          'body',
          'word',
        ]);
      }
      const created = { id: `w${api.words.length + 10}`, word, created_at: CREATED };
      api.words.push(created);
      return route.fulfill({ status: 201, headers, json: created });
    }
    if (path.includes('/admin/validation/words/') && method === 'DELETE') {
      const id = path.split('/').pop() ?? '';
      api.removed.push(id);
      api.words = api.words.filter((item) => item.id !== id);
      return route.fulfill({ status: 204, headers });
    }
    if (path.endsWith('/admin/validation/characters') && method === 'POST') {
      const raw = String((request.postDataJSON() as { character: string }).character);
      if (/^[\p{L}\p{N}]$/u.test(raw)) {
        return error(
          422,
          'character_letter_or_digit',
          'Letters and digits cannot be prohibited. Add a word instead.',
          ['body', 'character'],
        );
      }
      if (!/^U\+200B$/i.test(raw) && raw !== ZWSP) {
        return error(422, 'character_invalid', 'Paste one character, or type its code point.', [
          'body',
          'character',
        ]);
      }
      const created: Character = {
        id: 'c1',
        character: ZWSP,
        code_point: 'U+200B',
        name: 'Zero Width Space',
        visible: false,
        created_at: CREATED,
      };
      api.characters.push(created);
      return route.fulfill({ status: 201, headers, json: created });
    }
    if (path.endsWith('/admin/validation/check')) {
      const { text } = request.postDataJSON() as { text: string };
      const found = problems(text, api.words, api.characters, 'text');
      return route.fulfill({
        status: 200,
        headers,
        json: { passed: found.length === 0, problems: found },
      });
    }
    if (path.endsWith('/admin/validation/check-file')) {
      const filename = url.searchParams.get('filename');
      const body = request.postDataBuffer()?.toString('utf-8') ?? '';
      api.checked.push({ filename, body });
      const found = problems(body, api.words, api.characters, 'file').map((item) => ({
        ...item,
        msg: item.msg.replace('Remove the', 'The file contains the'),
      }));
      return route.fulfill({
        status: 200,
        headers,
        json: { passed: found.length === 0, problems: found },
      });
    }
    if (/\/listings\/(requests|offers)$/.test(path)) {
      const body = request.postDataJSON() as Record<string, unknown>;
      api.created.push(body);
      const found = ['title', 'description'].flatMap((field) =>
        problems(String(body[field] ?? ''), api.words, api.characters, field).map((item) => ({
          loc: ['body', field],
          msg: item.msg,
          type: item.type,
        })),
      );
      return route.fulfill({ status: 422, headers, json: { detail: found } });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return api;
}

test('the administrator prohibits the word casino and allows it again', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/validation');

  await expect(page.getByRole('link', { name: 'Validation rules', exact: true })).toHaveAttribute(
    'aria-current',
    'page',
  );
  const list = page.getByRole('list', { name: 'Prohibited words' });
  await expect(list.getByRole('listitem')).toHaveText([/gambling/]);

  const input = page.getByLabel('Word or phrase');
  await page.getByRole('button', { name: 'Add word' }).click();
  await expect(page.getByText('Enter a word or phrase.')).toBeVisible();
  await expect(input).toBeFocused();

  await input.fill('Casino');
  await page.getByRole('button', { name: 'Add word' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'casino' })).toHaveText(
    '“casino” is prohibited in listings and creatives from now on.',
  );
  await expect(list.getByRole('listitem')).toHaveText([/casino/, /gambling/]);
  await expect(input).toHaveValue('');

  await input.fill('casino');
  await page.getByRole('button', { name: 'Add word' }).click();
  await expect(page.getByText('“casino” is already prohibited.')).toBeVisible();
  await expect(input).toHaveAttribute('aria-invalid', 'true');

  await page.getByRole('button', { name: 'Remove casino' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'allowed again' })).toHaveText(
    '“casino” is allowed again.',
  );
  await expect(list.getByRole('listitem')).toHaveCount(1);
  expect(api.removed).toEqual(['w11']);
});

test('the administrator prohibits the zero-width space', async ({ page }) => {
  await mockApi(page);
  await page.goto('/admin/validation');

  await expect(page.getByText('No prohibited characters yet.')).toBeVisible();
  const input = page.getByLabel('Character or code point');
  await input.fill('a');
  await page.getByRole('button', { name: 'Add character' }).click();
  await expect(
    page.getByText('Letters and digits cannot be prohibited. Add a word instead.'),
  ).toBeVisible();
  await expect(input).toBeFocused();

  await input.fill('U+200B');
  await page.getByRole('button', { name: 'Add character' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'U+200B' })).toHaveText(
    'U+200B Zero Width Space is prohibited in listings and creatives from now on.',
  );
  const list = page.getByRole('list', { name: 'Prohibited characters' });
  await expect(list.getByRole('listitem')).toHaveCount(1);
  await expect(list).toContainText('U+200B');
  await expect(page.getByRole('button', { name: 'Remove U+200B Zero Width Space' })).toBeVisible();
});

const ZERO_WIDTH_SPACE: Character = {
  id: 'c1',
  character: ZWSP,
  code_point: 'U+200B',
  name: 'Zero Width Space',
  visible: false,
  created_at: CREATED,
};

test('a sample text is checked against the rules', async ({ page }) => {
  await mockApi(page, { words: ['casino'], characters: [ZERO_WIDTH_SPACE] });
  await page.goto('/admin/validation');

  const result = page.locator('.check-result');
  await page.getByLabel('Sample text').fill('Spring sale at the shoe shop');
  await page.getByRole('button', { name: 'Check text' }).click();
  await expect(result).toHaveText('The text passes: no prohibited words or characters.');
  await expect(result).toBeFocused();

  await page.getByLabel('Sample text').fill(`Win big at the Casino${ZWSP} tonight`);
  await page.getByRole('button', { name: 'Check text' }).click();
  await expect(result).toContainText('The text would be rejected:');
  await expect(result.getByRole('listitem')).toHaveText([
    'Remove the prohibited character U+200B ZERO WIDTH SPACE.',
    'Remove the prohibited word “casino”.',
  ]);
});

test('a sample creative is checked against the rules', async ({ page, browserName }) => {
  // WebKit does not hand a fetch body that is a File to route handlers.
  test.skip(browserName === 'webkit', 'The mocked API cannot read the uploaded file in WebKit.');
  const api = await mockApi(page, { words: ['casino'], characters: [ZERO_WIDTH_SPACE] });
  await page.goto('/admin/validation');

  const result = page.locator('.check-result');
  await page.getByLabel('Sample creative').setInputFiles({
    name: 'banner.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from(`Hidden${ZWSP}text`, 'utf-8'),
  });
  await page.getByRole('button', { name: 'Check file' }).click();
  await expect(result).toContainText('banner.txt would be rejected:');
  await expect(result.getByRole('listitem')).toHaveText([
    'The file contains the prohibited character U+200B ZERO WIDTH SPACE.',
  ]);
  expect(api.checked).toEqual([{ filename: 'banner.txt', body: `Hidden${ZWSP}text` }]);
});

test('a listing with a prohibited word shows the problem under the field', async ({ page }) => {
  const api = await mockApi(page, { role: 'provider', words: ['casino'] });
  await page.goto('/listings/new');

  await page.getByLabel('Category').selectOption('website-banners');
  await page.getByLabel('Title').fill('Casino banner on a sports site');
  await page.getByLabel('Description').fill('A display banner placement on a sports news site.');
  await page.getByLabel('Price (UAH)').fill('3500');
  await page.getByLabel('Delivery time in days').fill('5');
  await page.getByRole('button', { name: 'Publish offering' }).click();

  await expect(page.getByText('Remove the prohibited word “casino”.')).toBeVisible();
  await expect(page.getByLabel('Title')).toHaveAttribute('aria-invalid', 'true');
  await expect(page).toHaveURL('/listings/new');
  expect(api.created).toHaveLength(1);
});

test('only administrators manage the validation rules', async ({ page }) => {
  await mockApi(page, { role: 'provider' });
  await page.goto('/admin/validation');

  await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
  await expect(page.getByLabel('Word or phrase')).toHaveCount(0);
});

test('the validation page has no accessibility violations', async ({ page }) => {
  await mockApi(page, {
    words: ['casino', 'gambling'],
    characters: [
      {
        id: 'c1',
        character: ZWSP,
        code_point: 'U+200B',
        name: 'Zero Width Space',
        visible: false,
        created_at: CREATED,
      },
      {
        id: 'c2',
        character: '$',
        code_point: 'U+0024',
        name: 'Dollar Sign',
        visible: true,
        created_at: CREATED,
      },
    ],
  });
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/admin/validation');
    await page.getByLabel('Sample text').fill('Casino night');
    await page.getByRole('button', { name: 'Check text' }).click();
    await expect(page.locator('.check-result')).toContainText('would be rejected');

    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
    expect(results.violations).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  }
});
