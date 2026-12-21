import { json } from '@sveltejs/kit';
import { ADIFY_ANDROID_CERT_SHA256 } from '$app/env/private';
import { assetLinks } from '#lib/links/asset-links.ts';
import type { RequestHandler } from './$types';

// ADY-063: Android verifies App Links against this file. It must be served over HTTPS as
// application/json, with no redirect, from the host the app was built for (ADIFY_LINK_HOST).
export const GET: RequestHandler = () =>
  json(assetLinks(ADIFY_ANDROID_CERT_SHA256), {
    headers: { 'cache-control': 'public, max-age=300' },
  });
