import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';
import type { Order } from '#lib/orders/api.ts';

// FR-125 (ADY-057): how a validated creative is shown, decided by the order's requirements
// snapshot. "plain" is the file on its own, used when the SRS names no frame or mock-up for
// the placement, or the snapshot says too little about it.
export type Placement = 'banner' | 'social' | 'in-app' | 'plain';

// A creative or a proposed replacement: whatever has a file and its measurements.
export interface PreviewItem {
  filename: string | null;
  content_type: string | null;
  url: string | null;
  text: string | null;
  width: number | null;
  height: number | null;
}

const IMAGES = ['image/jpeg', 'image/png', 'image/gif'];

export function mediaKind(item: PreviewItem): 'image' | 'video' | null {
  if (!item.url || !item.content_type) return null;
  if (IMAGES.includes(item.content_type)) return 'image';
  return item.content_type === 'video/mp4' ? 'video' : null;
}

export function placementOf(order: Order, item: PreviewItem): Placement {
  const { category, preset } = order.requirements;
  if (category === 'social-media-posts') return 'social';
  if (!mediaKind(item) || !item.width || !item.height) return 'plain';
  if (category === 'in-app-mobile-ads') return 'in-app';
  // A banner frame needs a pixel size recorded in the order.
  const specified = preset?.dimensions?.some(
    (size) => size.width === item.width && size.height === item.height,
  );
  return category === 'website-banners' && specified ? 'banner' : 'plain';
}

// PDF and text files have no preview. A social post may be a text alone.
export function hasPreview(order: Order, item: PreviewItem): boolean {
  if (mediaKind(item)) return true;
  return placementOf(order, item) === 'social' && !item.filename && Boolean(item.text);
}

// Creative files need the access token, so they are fetched and shown from memory.
export async function fetchPreview(url: string, signal: AbortSignal): Promise<Blob | null> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}${url}`, {
      headers: { Authorization: `Bearer ${session.accessToken}` },
      signal,
    });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}
