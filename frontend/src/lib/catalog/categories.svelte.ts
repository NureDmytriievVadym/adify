import { PUBLIC_API_BASE_URL } from '$app/env/public';
import type { IconName } from '#lib/components/Icon.svelte';

// FR-014, FR-114, FR-115: administrators rename, deactivate, and add ad categories and change
// their placement presets. Pages start with the six default categories and switch to the
// API's list once it answers, so a rename shows everywhere without a deployment.

export interface Dimension {
  width: number;
  height: number;
}

/** The limits a category's creatives must meet; an empty list or `null` means no limit. */
export interface PlacementPreset {
  formats: string[];
  dimensions: Dimension[];
  /** 1 KB = 1,024 bytes. */
  max_file_size_kb: number | null;
  max_duration_seconds: number | null;
}

export interface ApiCategory {
  slug: string;
  name: string;
  /** Only active categories are offered for new listings; listings keep inactive ones. */
  active: boolean;
  position: number;
  /** What a listing published in this category now copies. */
  preset: PlacementPreset;
}

export interface Category {
  /** The permanent slug that listings store. */
  id: string;
  name: string;
  /** The label of home-page tiles. */
  short: string;
  icon: IconName;
  description: string;
  active: boolean;
  preset: PlacementPreset;
}

/** The formats a preset can allow, in the order the API returns them. */
export const CREATIVE_FORMATS = ['JPG', 'PNG', 'GIF', 'WEBP', 'MP4', 'PDF', 'TXT'] as const;

const preset = (
  formats: string[],
  dimensions: [number, number][],
  max_file_size_kb: number | null,
  max_duration_seconds: number | null = null,
): PlacementPreset => ({
  formats,
  dimensions: dimensions.map(([width, height]) => ({ width, height })),
  max_file_size_kb,
  max_duration_seconds,
});

// The categories every installation starts with (migration 0018), used until the API answers.
const DEFAULTS: ApiCategory[] = [
  {
    slug: 'website-banners',
    name: 'Website banners',
    preset: preset(
      ['JPG', 'PNG', 'GIF'],
      [
        [728, 90],
        [300, 250],
        [160, 600],
        [320, 50],
      ],
      150,
    ),
  },
  {
    slug: 'sponsored-articles',
    name: 'Sponsored articles',
    preset: preset(['JPG', 'PNG', 'PDF', 'TXT'], [], 5120),
  },
  {
    slug: 'social-media-posts',
    name: 'Social media posts',
    preset: preset(
      ['JPG', 'PNG', 'MP4'],
      [
        [1080, 1080],
        [1080, 1350],
        [1080, 1920],
      ],
      30720,
      60,
    ),
  },
  {
    slug: 'video-integrations',
    name: 'Video integrations',
    preset: preset(
      ['MP4'],
      [
        [1920, 1080],
        [1080, 1920],
      ],
      51200,
      60,
    ),
  },
  {
    slug: 'stream-ads',
    name: 'Stream ads',
    preset: preset(['PNG', 'GIF', 'MP4'], [[1920, 1080]], 10240, 30),
  },
  {
    slug: 'in-app-mobile-ads',
    name: 'In-app mobile ads',
    preset: preset(
      ['JPG', 'PNG', 'GIF'],
      [
        [320, 50],
        [300, 250],
        [320, 480],
      ],
      150,
    ),
  },
].map((item, index) => ({ ...item, active: true, position: index + 1 }));

// Presentation only. A category an administrator added gets the generic look.
const LOOKS: Record<string, { icon: IconName; description: string; short?: string }> = {
  'website-banners': { icon: 'globe', description: 'A place on the pages your customers visit.' },
  'sponsored-articles': { icon: 'article', description: 'Give your story room to be read.' },
  'social-media-posts': {
    icon: 'social',
    description: 'Join the conversations that matter.',
    short: 'Social media',
  },
  'video-integrations': {
    icon: 'video',
    description: 'Put your brand in the next great watch.',
  },
  'stream-ads': { icon: 'stream', description: 'Be part of the live moment.' },
  'in-app-mobile-ads': { icon: 'mobile', description: 'Meet people in their everyday apps.' },
};
const DEFAULT_NAMES = new Map(DEFAULTS.map((item) => [item.slug, item.name]));

function toCategory(item: ApiCategory): Category {
  const look = LOOKS[item.slug] ?? { icon: 'globe', description: 'Internet advertising.' };
  // A shorter tile label only while the category keeps its original name.
  const short = look.short && DEFAULT_NAMES.get(item.slug) === item.name ? look.short : item.name;
  return {
    id: item.slug,
    name: item.name,
    short,
    icon: look.icon,
    description: look.description,
    active: item.active,
    preset: item.preset,
  };
}

/** Every category in display order, inactive ones included. Mutated in place when loaded. */
export const categories: Category[] = $state(DEFAULTS.map(toCategory));

/** The categories new listings can choose. */
export const offeredCategories = () => categories.filter((item) => item.active);

export const findCategory = (id: string) => categories.find((item) => item.id === id);

export const categoryName = (id: string) => findCategory(id)?.name ?? id;

/** Replace the list, e.g. with an administrator's view after a change. */
export function setCategories(items: ApiCategory[]) {
  const sorted = [...items].sort((a, b) => a.position - b.position || a.name.localeCompare(b.name));
  categories.splice(0, categories.length, ...sorted.map(toCategory));
}

let loading: Promise<void> | null = null;

/** Fetch the current categories; on failure the list in hand stays. */
export function loadCategories(): Promise<void> {
  loading ??= fetch(`${PUBLIC_API_BASE_URL}/api/v1/categories`)
    .then(async (response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const items = (await response.json()) as ApiCategory[];
      if (Array.isArray(items) && items.length) setCategories(items);
    })
    .catch(() => {
      // Keep what we have; the API checks the category of every listing anyway.
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}

/** 150 KB, or 10 MB for whole megabytes. */
export function formatKilobytes(kilobytes: number): string {
  if (kilobytes >= 1024 && kilobytes % 1024 === 0) return `${kilobytes / 1024} MB`;
  return `${new Intl.NumberFormat('en-US').format(kilobytes)} KB`;
}

export const formatDimension = ({ width, height }: Dimension) => `${width} × ${height}`;

export const presetIsEmpty = (value: PlacementPreset | null | undefined) =>
  !value ||
  (!value.formats.length &&
    !value.dimensions.length &&
    value.max_file_size_kb === null &&
    value.max_duration_seconds === null);

/** The preset as label/value lines, leaving out what it does not limit. */
export function presetLines(value: PlacementPreset): { label: string; value: string }[] {
  const lines: { label: string; value: string }[] = [];
  if (value.formats.length) lines.push({ label: 'Formats', value: value.formats.join(', ') });
  if (value.dimensions.length)
    lines.push({
      label: 'Sizes',
      value: `${value.dimensions.map(formatDimension).join(', ')} px`,
    });
  if (value.max_file_size_kb !== null)
    lines.push({ label: 'Maximum file size', value: formatKilobytes(value.max_file_size_kb) });
  if (value.max_duration_seconds !== null)
    lines.push({
      label: 'Maximum duration',
      value: `${value.max_duration_seconds} ${value.max_duration_seconds === 1 ? 'second' : 'seconds'}`,
    });
  return lines;
}

/** One line for hints: "JPG, PNG, GIF · 728 × 90 px · up to 150 KB". */
export function presetSummary(value: PlacementPreset): string {
  const parts: string[] = [];
  if (value.formats.length) parts.push(value.formats.join(', '));
  if (value.dimensions.length) parts.push(`${value.dimensions.map(formatDimension).join(', ')} px`);
  if (value.max_file_size_kb !== null)
    parts.push(`up to ${formatKilobytes(value.max_file_size_kb)}`);
  if (value.max_duration_seconds !== null) parts.push(`up to ${value.max_duration_seconds} s`);
  return parts.join(' · ');
}
