import {
  CREATIVE_FORMATS,
  type ApiCategory,
  type Dimension,
  type PlacementPreset,
} from './categories.svelte.ts';
import { load, send, type LoadResult, type SendResult } from './request.ts';

// FR-114, FR-115, FR-116: the administrator's category page. Every change is audited.

export interface AdminCategory extends ApiCategory {
  /** Listings that use the category and are active now. */
  active_listings: number;
  /** Listings that use it in any state; any use blocks deleting it. */
  listings: number;
}

export interface CategoryChanges {
  name?: string;
  active?: boolean;
  preset?: PlacementPreset;
}

export const fetchAdminCategories = (): Promise<LoadResult<AdminCategory[]>> =>
  load('admin/categories', 'categories');

export const createCategory = (body: {
  name: string;
  slug?: string;
}): Promise<SendResult<AdminCategory>> =>
  send('admin/categories', 'POST', body, 'The category could not be added. Try again.');

export const updateCategory = (
  slug: string,
  changes: CategoryChanges,
): Promise<SendResult<AdminCategory>> =>
  send(
    `admin/categories/${encodeURIComponent(slug)}`,
    'PATCH',
    changes,
    'The category could not be saved. Try again.',
  );

export const deleteCategory = (slug: string): Promise<SendResult<undefined>> =>
  send(
    `admin/categories/${encodeURIComponent(slug)}`,
    'DELETE',
    undefined,
    'The category could not be deleted. Try again.',
  );

/** The editable form of a preset: numbers and sizes as the administrator types them. */
export interface PresetDraft {
  formats: string[];
  /** "728x90, 300x250" */
  dimensions: string;
  maxFileSizeKb: string;
  maxDurationSeconds: string;
}

export const draftOf = (preset: PlacementPreset): PresetDraft => ({
  formats: [...preset.formats],
  dimensions: preset.dimensions.map(({ width, height }) => `${width}x${height}`).join(', '),
  maxFileSizeKb: preset.max_file_size_kb === null ? '' : String(preset.max_file_size_kb),
  maxDurationSeconds:
    preset.max_duration_seconds === null ? '' : String(preset.max_duration_seconds),
});

export type PresetField = 'formats' | 'dimensions' | 'max_file_size_kb' | 'max_duration_seconds';

const SIZE = /^(\d{1,5})\s*[x×*]\s*(\d{1,5})$/i;

function whole(raw: string, max: number): number | null | undefined {
  const value = raw.trim().replace(/[\s,]/g, '');
  if (!value) return null;
  if (!/^\d+$/.test(value) || Number(value) < 1 || Number(value) > max) return undefined;
  return Number(value);
}

/** The preset to send, or the problems found before sending (mirrors the API's limits). */
export function presetFromDraft(
  draft: PresetDraft,
):
  | { ok: true; preset: PlacementPreset }
  | { ok: false; errors: Partial<Record<PresetField, string>> } {
  const errors: Partial<Record<PresetField, string>> = {};
  const dimensions: Dimension[] = [];
  for (const part of draft.dimensions.split(/[,;\n]+/)) {
    const text = part.trim();
    if (!text) continue;
    const match = SIZE.exec(text);
    const width = Number(match?.[1]);
    const height = Number(match?.[2]);
    if (!match || width < 1 || height < 1 || width > 10000 || height > 10000) {
      errors.dimensions = `“${text}” is not a size. Write sizes as width x height, such as 728x90.`;
      break;
    }
    if (!dimensions.some((item) => item.width === width && item.height === height))
      dimensions.push({ width, height });
  }
  if (!errors.dimensions && dimensions.length > 12) errors.dimensions = 'Use at most 12 sizes.';
  const size = whole(draft.maxFileSizeKb, 512000);
  if (size === undefined) errors.max_file_size_kb = 'Enter whole kilobytes from 1 to 512,000.';
  const duration = whole(draft.maxDurationSeconds, 3600);
  if (duration === undefined) errors.max_duration_seconds = 'Enter whole seconds from 1 to 3,600.';
  if (Object.keys(errors).length) return { ok: false, errors };
  return {
    ok: true,
    preset: {
      // The API's order, so an unchanged preset compares equal.
      formats: CREATIVE_FORMATS.filter((name) => draft.formats.includes(name)),
      dimensions,
      max_file_size_kb: size ?? null,
      max_duration_seconds: duration ?? null,
    },
  };
}

export const samePreset = (a: PlacementPreset, b: PlacementPreset) =>
  JSON.stringify(a) === JSON.stringify(b);
