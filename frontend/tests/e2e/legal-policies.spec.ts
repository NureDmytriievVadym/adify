import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// ADY-047 (SRS §2.4, OTH-003): the policies are published and linked from the footer.

const TITLES = [
  'Terms of service',
  'Privacy policy',
  'Payment and escrow terms',
  'Advertising content policy',
  'Dispute policy',
  'Review policy',
  'Moderation procedures',
];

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
