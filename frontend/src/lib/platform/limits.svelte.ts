import { PUBLIC_API_BASE_URL } from '$app/env/public';

// FR-113: the listing attachment limits are platform settings. The forms start with the
// defaults and switch to the values in effect once the API answers.
export const attachmentLimits = $state({ maxFiles: 5, maxBytes: 10 * 1024 * 1024 });

let loading: Promise<void> | null = null;

export function loadAttachmentLimits(): Promise<void> {
  loading ??= fetch(`${PUBLIC_API_BASE_URL}/api/v1/settings/public`)
    .then(async (response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = (await response.json()) as {
        max_listing_attachments: number;
        max_attachment_size_mb: number;
      };
      attachmentLimits.maxFiles = body.max_listing_attachments;
      attachmentLimits.maxBytes = body.max_attachment_size_mb * 1024 * 1024;
    })
    .catch(() => {
      // Keep the defaults; the API still enforces the real limits, so try again next time.
      loading = null;
    });
  return loading;
}

/** "10 MB" */
export const megabytes = (bytes: number) => `${Math.round(bytes / 1024 / 1024)} MB`;
