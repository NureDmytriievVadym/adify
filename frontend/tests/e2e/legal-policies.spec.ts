import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-047 (SRS §2.4, OTH-003): the policies are published, linked from the footer, and the
// terms and privacy policy must be accepted to register.

const TITLES = [
  'Terms of service',
  'Privacy policy',
  'Payment and escrow terms',
  'Advertising content policy',
  'Dispute policy',
  'Review policy',
  'Moderation procedures',
];

const cors = {
  'access-control-allow-origin': '*',
  'access-control-allow-headers': '*',
  'access-control-allow-methods': 'POST',
};

async function mockRegistration(page: Page) {
  const requests: Record<string, string>[] = [];
  await page.route('**/api/v1/accounts', async (route) => {
    if (route.request().method() === 'OPTIONS')
      return route.fulfill({ status: 204, headers: cors });
    requests.push(route.request().postDataJSON() as Record<string, string>);
    return route.fulfill({
      status: 201,
      headers: cors,
      json: {
        id: '1',
        display_name: 'Olena Koval',
        email: 'olena@example.com',
        phone: '+380671234567',
        role: 'customer',
        email_verified: false,
        phone_verified: false,
      },
    });
  });
  // Registration signs the user in; refusing it leaves the welcome card on screen.
  await page.route('**/api/v1/auth/*', async (route) => {
    const origin = (await route.request().headerValue('origin')) ?? '*';
    const headers = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'content-type',
      'access-control-allow-methods': 'POST',
    };
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    return route.fulfill({ status: 401, headers, json: { detail: [] } });
  });
  return requests;
}

async function fillForm(page: Page) {
  await page.getByRole('radio', { name: /Customer/ }).check();
  await page.getByLabel('Display name').fill('Olena Koval');
  await page.getByLabel('Email address').fill('olena@example.com');
  await page.getByLabel('Phone number').fill('671234567');
  await page.getByLabel('Password').fill('secret123');
}

test('the policies page lists every policy and passes the accessibility audit', async ({
  page,
}) => {
  await page.goto('/legal');

  const list = page.getByRole('list', { name: 'Policies' });
  for (const title of TITLES) await expect(list.getByRole('link', { name: title })).toBeVisible();
  await expect(list.getByRole('link')).toHaveCount(TITLES.length);
  await expect(page.getByRole('note')).toContainText('drafts');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('every policy opens with its sections, the draft notice and links to the others', async ({
  page,
}) => {
  await page.goto('/legal');
  for (const title of TITLES) {
    await page.getByRole('list', { name: 'Policies' }).getByRole('link', { name: title }).click();
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
    await expect(page.getByRole('note')).toContainText('Draft for legal review');
    expect(await page.locator('.policy-body section').count()).toBeGreaterThan(2);
    await expect(
      page.getByRole('navigation', { name: 'Other policies' }).getByRole('link'),
    ).toHaveCount(TITLES.length - 1);
    await page.getByRole('link', { name: '← All policies' }).click();
  }
});

test('a policy states the rules from the SRS and what is still open', async ({ page }) => {
  await page.goto('/legal/payment-and-escrow-terms');
  await expect(page.getByText('The commission is 10% by default.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Still to be confirmed' })).toBeVisible();

  await page.goto('/legal/dispute-policy');
  await expect(page.getByText('has 3 business days to add counter-evidence')).toBeVisible();

  await page.goto('/legal/privacy-policy');
  await expect(page.getByText('Adify does not receive or store card numbers.')).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});

test('an unknown policy is a not-found page', async ({ page }) => {
  const response = await page.goto('/legal/no-such-policy');

  expect(response?.status()).toBe(404);
  await expect(page.getByRole('heading', { name: 'A little off the path.' })).toBeVisible();
});

test('the footer links to the policies', async ({ page }) => {
  await page.goto('/how-it-works');
  const footer = page.getByRole('navigation', { name: 'Policies' });

  await expect(footer.getByRole('link', { name: 'Terms' })).toHaveAttribute(
    'href',
    '/legal/terms-of-service',
  );
  await expect(footer.getByRole('link', { name: 'Privacy' })).toHaveAttribute(
    'href',
    '/legal/privacy-policy',
  );
  await footer.getByRole('link', { name: 'All policies' }).click();
  await expect(page).toHaveURL(/\/legal$/);
});

test('registration needs the terms and privacy policy accepted', async ({ page }) => {
  const requests = await mockRegistration(page);
  await page.goto('/register');
  await fillForm(page);

  await page.getByRole('button', { name: 'Create account' }).click();

  const consent = page.getByRole('checkbox', { name: /I agree to the/ });
  await expect(
    page.getByText('Accept the terms of service and the privacy policy to continue'),
  ).toBeVisible();
  await expect(consent).toBeFocused();
  await expect(consent).toHaveAttribute('aria-invalid', 'true');
  expect(requests).toEqual([]);

  await consent.check();
  await expect(page.getByText('Accept the terms of service')).toHaveCount(0);
  await page.getByRole('button', { name: 'Create account' }).click();

  await expect(page.getByRole('heading', { name: 'Welcome, Olena Koval.' })).toBeVisible();
  expect(requests).toHaveLength(1);
});

test('the consent links open the policies in a new tab', async ({ page }) => {
  await page.goto('/register');
  const label = page.locator('.consent-option');

  await expect(label.getByRole('link', { name: 'Terms of service' })).toHaveAttribute(
    'href',
    '/legal/terms-of-service',
  );
  await expect(label.getByRole('link', { name: 'Privacy policy' })).toHaveAttribute(
    'href',
    '/legal/privacy-policy',
  );
  await expect(label.getByRole('link', { name: 'Terms of service' })).toHaveAttribute(
    'target',
    '_blank',
  );
  // Following a link does not tick the box.
  await expect(page.getByRole('checkbox', { name: /I agree to the/ })).not.toBeChecked();
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag21a']).analyze();
  expect(audit.violations).toEqual([]);
});
