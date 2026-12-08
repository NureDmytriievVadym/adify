// FR-014, FR-114: the categories come from the API, so administrators can rename and add
// them; `categories` starts with the six defaults and updates once loaded.
export { categories, categoryName } from '#lib/catalog/categories.svelte.ts';

export const formatUah = (amount: number) =>
  `${new Intl.NumberFormat('en-US', { minimumFractionDigits: Number.isInteger(amount) ? 0 : 2 }).format(amount)} UAH`;
