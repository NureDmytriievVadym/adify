import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-054 (FR-014, FR-114–FR-116): administrators manage ad categories and placement presets.

type Role = 'administrator' | 'provider' | 'customer';

interface Preset {
  formats: string[];
  dimensions: { width: number; height: number }[];
  max_file_size_kb: number | null;
  max_duration_seconds: number | null;
}

interface Category {
  slug: string;
  name: string;
  active: boolean;
  position: number;
  preset: Preset;
  active_listings: number;
  listings: number;
}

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

const preset = (
  formats: string[],
  sizes: [number, number][],
  kb: number | null,
  seconds: number | null = null,
): Preset => ({
  formats,
  dimensions: sizes.map(([width, height]) => ({ width, height })),
  max_file_size_kb: kb,
  max_duration_seconds: seconds,
});

const BANNERS = preset(
  ['JPG', 'PNG', 'GIF'],
  [
    [728, 90],
    [300, 250],
  ],
  150,
);

function defaults(): Category[] {
  return [
    ['website-banners', 'Website banners', BANNERS, 1, 1],
    ['sponsored-articles', 'Sponsored articles', preset(['PDF', 'TXT'], [], 5120), 0, 0],
    ['social-media-posts', 'Social media posts', preset(['JPG', 'MP4'], [], 30720, 60), 0, 0],
    ['video-integrations', 'Video integrations', preset(['MP4'], [], 51200, 60), 0, 0],
    ['stream-ads', 'Stream ads', preset(['MP4'], [[1920, 1080]], 10240, 30), 2, 3],
    ['in-app-mobile-ads', 'In-app mobile ads', preset(['PNG'], [[320, 50]], 150), 0, 0],
  ].map(([slug, name, value, active_listings, listings], index) => ({
    slug: slug as string,
    name: name as string,
    active: true,
    position: index + 1,
    preset: value as Preset,
    active_listings: active_listings as number,
    listings: listings as number,
  }));
}

async function mockApi(page: Page, options: { role?: Role | null; categories?: Category[] } = {}) {
  const { role = 'administrator' } = options;
  const categories = options.categories ?? defaults();
  const api = {
    patches: [] as { slug: string; body: Record<string, unknown> }[],
    deleted: [] as string[],
    created: [] as Record<string, unknown>[],
    categories,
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
    const path = new URL(request.url()).pathname;
    const error = (status: number, type: string, msg: string, loc = ['body']) =>
      route.fulfill({ status, headers, json: { detail: [{ loc, msg, type }] } });

    if (path.endsWith('/auth/refresh')) {
      if (!role) return route.fulfill({ status: 401, headers, json: { detail: [] } });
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
    if (path.endsWith('/api/v1/categories')) {
      const json = categories.map(({ slug, name, active, position, preset: value }) => ({
        slug,
        name,
        active,
        position,
        preset: value,
      }));
      return route.fulfill({ status: 200, headers, json });
    }
    if (path.includes('/admin/categories') && role !== 'administrator') {
      return error(403, 'administrator_required', 'Only administrators can do this.', [
        'header',
        'Authorization',
      ]);
    }
    if (path.endsWith('/admin/categories') && method === 'GET') {
      return route.fulfill({ status: 200, headers, json: categories });
    }
    if (path.endsWith('/admin/categories') && method === 'POST') {
      const body = request.postDataJSON() as { name: string; slug?: string };
      api.created.push(body);
      const created: Category = {
        slug: body.slug ?? body.name.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
        name: body.name,
        active: true,
        position: categories.length + 1,
        preset: preset([], [], null),
        active_listings: 0,
        listings: 0,
      };
      categories.push(created);
      return route.fulfill({ status: 201, headers, json: created });
    }
    const slug = decodeURIComponent(path.split('/admin/categories/')[1] ?? '');
    const category = categories.find((item) => item.slug === slug);
    if (path.includes('/admin/categories/') && !category) {
      return error(404, 'category_not_found', 'This category could not be found.');
    }
    if (category && method === 'PATCH') {
      const body = request.postDataJSON() as Partial<Category>;
      api.patches.push({ slug, body });
      if (body.name && categories.some((item) => item !== category && item.name === body.name)) {
        return error(
          409,
          'category_name_taken',
          `Another category is already called ${body.name}.`,
          ['body', 'name'],
        );
      }
      Object.assign(category, body);
      return route.fulfill({ status: 200, headers, json: category });
    }
    if (category && method === 'DELETE') {
      if (category.listings) {
        return error(
          409,
          'category_in_use',
          `${category.name} is used by ${category.active_listings} active listings, so it cannot be deleted. Deactivate it instead.`,
        );
      }
      api.deleted.push(slug);
      categories.splice(categories.indexOf(category), 1);
      return route.fulfill({ status: 204, headers });
    }
    return route.fulfill({ status: 404, headers, json: { detail: [] } });
  });
  return api;
}

const card = (page: Page, name: string) =>
  page.getByRole('listitem').filter({ has: page.getByRole('heading', { name, exact: true }) });

test('the administrator renames Stream ads to Live-stream ads', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  await expect(page.getByRole('link', { name: 'Categories', exact: true })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await page.getByRole('button', { name: 'Edit Stream ads' }).click();
  const name = page.getByRole('form', { name: 'Edit Stream ads' }).getByLabel('Name');
  await expect(name).toBeFocused();
  await name.fill('Live-stream ads');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByRole('heading', { name: 'Live-stream ads' })).toBeVisible();
  const notice = card(page, 'Live-stream ads').getByRole('status');
  await expect(notice).toHaveText('Saved. Renamed from Stream ads to Live-stream ads.');
  await expect(notice).toBeFocused();
  expect(api.patches).toEqual([{ slug: 'stream-ads', body: { name: 'Live-stream ads' } }]);
  await expect(
    card(page, 'Live-stream ads').getByText('stream-ads', { exact: true }),
  ).toBeVisible();
});

test('a new website-banner preset applies to new listings', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  const banners = card(page, 'Website banners');
  await expect(banners.getByText('150 KB')).toBeVisible();
  await page.getByRole('button', { name: 'Edit Website banners' }).click();
  await expect(page.getByLabel('Sizes in pixels')).toHaveValue('728x90, 300x250');
  await expect(page.getByRole('checkbox', { name: 'GIF' })).toBeChecked();
  await page.getByLabel('Maximum file size (KB)').fill('200');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(banners.getByRole('status')).toHaveText(
    'Saved. The new preset applies to listings published from now on; existing listings and orders keep theirs.',
  );
  await expect(banners.getByText('200 KB')).toBeVisible();
  expect(api.patches).toEqual([
    {
      slug: 'website-banners',
      body: { preset: { ...BANNERS, max_file_size_kb: 200 } },
    },
  ]);
});

test('preset values are checked before saving', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  await page.getByRole('button', { name: 'Edit Website banners' }).click();
  await page.getByLabel('Sizes in pixels').fill('728x90, wide');
  await page.getByLabel('Maximum file size (KB)').fill('0');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(
    page.getByText('“wide” is not a size. Write sizes as width x height, such as 728x90.'),
  ).toBeVisible();
  await expect(page.getByText('Enter whole kilobytes from 1 to 512,000.')).toBeVisible();
  await expect(page.getByLabel('Sizes in pixels')).toBeFocused();
  expect(api.patches).toHaveLength(0);
});

test('a category used by active listings can only be deactivated', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  const stream = card(page, 'Stream ads');
  await expect(
    stream.getByText('2 active listings and 1 paused, expired, or deleted'),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Delete Stream ads' }).click();

  const alert = stream.getByRole('alert');
  await expect(alert).toHaveText(
    'Stream ads is used by 2 active listings, so it cannot be deleted. Deactivate it instead: listings that use it keep it, and new listings cannot choose it.',
  );
  await expect(alert).toBeFocused();
  expect(api.deleted).toEqual([]);

  await page.getByRole('button', { name: 'Deactivate Stream ads' }).click();

  await expect(stream.getByText('Inactive', { exact: true })).toBeVisible();
  await expect(stream.getByRole('status')).toHaveText(
    'Stream ads is deactivated. New listings cannot choose it; listings that use it keep it.',
  );
  await expect(page.getByRole('button', { name: 'Activate Stream ads' })).toBeVisible();
  expect(api.patches).toEqual([{ slug: 'stream-ads', body: { active: false } }]);
});

test('an unused category is deleted after confirmation', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  await page.getByRole('button', { name: 'Delete In-app mobile ads' }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete In-app mobile ads?' });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: 'Delete category' }).click();

  await expect(
    page.getByRole('status').filter({ hasText: 'In-app mobile ads is deleted.' }),
  ).toBeFocused();
  await expect(page.getByRole('heading', { name: 'In-app mobile ads' })).toHaveCount(0);
  expect(api.deleted).toEqual(['in-app-mobile-ads']);
});

test('the administrator adds a category', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto('/admin/categories');

  await page.getByRole('button', { name: 'Add category' }).click();
  await expect(page.getByText('Use 2 to 60 characters.')).toBeVisible();
  await page.getByRole('form', { name: 'Add a category' }).getByLabel('Name').fill('Podcast ads');
  await page.getByRole('button', { name: 'Add category' }).click();

  const podcast = card(page, 'Podcast ads');
  await expect(podcast.getByRole('status')).toHaveText(
    'Podcast ads is added and offered for new listings. Set its placement preset with Edit.',
  );
  await expect(
    podcast.getByText('No placement preset: creatives have no fixed limits.'),
  ).toBeVisible();
  expect(api.created).toEqual([{ name: 'Podcast ads' }]);
});

test('the listing form offers active categories with their current names and presets', async ({
  page,
}) => {
  const categories = defaults();
  categories[4].name = 'Live-stream ads';
  categories[5].active = false;
  categories[0].preset = { ...BANNERS, max_file_size_kb: 200 };
  await mockApi(page, { role: 'provider', categories });
  await page.goto('/listings/new');

  const select = page.getByLabel('Category');
  await expect(select.locator('option', { hasText: 'Live-stream ads' })).toHaveCount(1);
  await expect(select.locator('option', { hasText: 'In-app mobile ads' })).toHaveCount(0);
  await select.selectOption('website-banners');
  await expect(
    page.getByText(
      'Current Website banners placement preset: JPG, PNG, GIF · 728 × 90, 300 × 250 px · up to 200 KB.',
      { exact: false },
    ),
  ).toBeVisible();
});

test('only administrators manage categories', async ({ page }) => {
  await mockApi(page, { role: 'customer' });
  await page.goto('/admin/categories');

  await expect(page.getByRole('heading', { name: 'Administrators only' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Edit/ })).toHaveCount(0);
});

test('the category page has no accessibility violations', async ({ page }) => {
  await mockApi(page);
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/admin/categories');
    await page.getByRole('button', { name: 'Edit Website banners' }).click();
    await page.getByRole('button', { name: 'Delete Stream ads' }).click();

    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
    expect(results.violations).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  }
});
