import { defineEnvVars } from '@sveltejs/kit/env';
import { parseFingerprints } from '#lib/links/asset-links.ts';

export const variables = defineEnvVars({
  PUBLIC_API_BASE_URL: {
    public: true,
    description: 'Origin of the Adify REST API that the browser calls.',
    schema: (value) => {
      const production = process.env.ADIFY_ENVIRONMENT === 'production';
      const url = URL.parse(value || (production ? '' : 'http://localhost:8000'));
      if (!url) throw new Error('PUBLIC_API_BASE_URL must be an absolute API origin.');
      const localHttp =
        !production &&
        url.protocol === 'http:' &&
        ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
      if ((url.protocol !== 'https:' && !localHttp) || url.href !== `${url.origin}/`) {
        throw new Error('Use an HTTPS API origin. HTTP is allowed only for local development.');
      }
      return url.origin;
    },
  },
  ADIFY_ANDROID_CERT_SHA256: {
    description:
      'Comma-separated SHA-256 fingerprints of the certificates that sign the Android app, ' +
      'published in /.well-known/assetlinks.json for Android App Links (ADY-063).',
    schema: parseFingerprints,
  },
});
