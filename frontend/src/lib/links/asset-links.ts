/** Package name of the Adify Android app (`applicationId` in mobile/android/app/build.gradle.kts). */
export const ANDROID_PACKAGE = 'app.adify.android';

const colonForm = /^[0-9A-F]{2}(?::[0-9A-F]{2}){31}$/;
const bareForm = /^[0-9A-F]{64}$/;

/**
 * Reads `ADIFY_ANDROID_CERT_SHA256`: comma-separated SHA-256 certificate fingerprints, as
 * `keytool -list -v` or `./gradlew signingReport` print them (`AB:CD:…`). The colons may be
 * left out. An empty value is allowed and publishes no app.
 */
export function parseFingerprints(value: string | undefined): string[] {
  const fingerprints = (value ?? '')
    .split(',')
    .map((item) => item.trim().toUpperCase())
    .filter(Boolean)
    .map((item) => (bareForm.test(item) ? item.match(/../g)!.join(':') : item));
  const invalid = fingerprints.filter((item) => !colonForm.test(item));
  if (invalid.length) {
    throw new Error(
      `ADIFY_ANDROID_CERT_SHA256 must list SHA-256 fingerprints such as AB:CD:…:EF (32 pairs); not ${invalid.join(', ')}.`,
    );
  }
  return [...new Set(fingerprints)];
}

/**
 * The Digital Asset Links statement that lets Android open Adify links in the app (ADY-063,
 * FR-131). Android fetches it from `/.well-known/assetlinks.json` when the app is installed.
 */
export function assetLinks(fingerprints: string[]) {
  if (!fingerprints.length) return [];
  return [
    {
      relation: ['delegate_permission/common.handle_all_urls'],
      target: {
        namespace: 'android_app',
        package_name: ANDROID_PACKAGE,
        sha256_cert_fingerprints: fingerprints,
      },
    },
  ];
}
