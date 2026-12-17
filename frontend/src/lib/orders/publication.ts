import { request } from './api.ts';

// FR-127 (ADY-059): where the provider says the ad was published, and what Adify's check found.
export interface PublicationWarning {
  code: string;
  message: string;
}

export interface Publication {
  url: string;
  submitted_at: string;
  checked_at: string;
  reachable: boolean | null;
  status_code: number | null;
  domain_result: 'matched' | 'mismatch' | 'no_verified_websites';
  matched_domain: string | null;
  warnings: PublicationWarning[];
}

export const MAX_URL_LENGTH = 2048;

// Mirrors the API rules so most mistakes are explained before sending. The URL is optional.
export function validatePublicationUrl(value: string): string | null {
  const text = value.trim();
  if (!text) return null;
  if (text.length > MAX_URL_LENGTH) return 'The link can be at most 2,048 characters long.';
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return 'Enter the link where the ad was published, for example https://example.com/page.';
  }
  if (!['http:', 'https:'].includes(url.protocol) || /\s/.test(text) || url.username) {
    return 'Enter the link where the ad was published, for example https://example.com/page.';
  }
  if (url.port) return 'Use a link without a custom port number.';
  return null;
}

export const fetchPublication = (orderId: string) =>
  request<Publication>(`/orders/${orderId}/publication`);
