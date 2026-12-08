<script lang="ts">
  import type { Order } from '#lib/orders/api.ts';
  import { fetchPreview, mediaKind, placementOf, type PreviewItem } from '#lib/orders/preview.ts';

  // FR-125 (ADY-057): a banner in a frame of its pixel size, a social media post or an in-app
  // ad in a phone mock-up, and the file on its own for every other placement.
  let { order, item, label }: { order: Order; item: PreviewItem; label: string } = $props();

  // The width of the mock-up's screen in CSS pixels, which in-app ads are scaled against.
  const SCREEN = 320;

  const url = $derived(item.url);
  const kind = $derived(mediaKind(item));
  const placement = $derived(placementOf(order, item));
  const alt = $derived(`Preview of ${item.filename ?? 'the creative'}`);
  const adWidth = $derived(`${(Math.min(item.width ?? SCREEN, SCREEN) / SCREEN) * 100}%`);

  let source: string | null = $state(null);
  let failed = $state(false);

  $effect(() => {
    if (!url || !kind) return;
    const controller = new AbortController();
    let created: string | null = null;
    source = null;
    failed = false;
    fetchPreview(url, controller.signal).then((blob) => {
      if (controller.signal.aborted) return;
      if (!blob) {
        failed = true;
        return;
      }
      created = URL.createObjectURL(blob);
      source = created;
    });
    return () => {
      controller.abort();
      if (created) URL.revokeObjectURL(created);
    };
  });
</script>

{#snippet media()}
  {#if !kind}
    <!-- A text-only post. -->
  {:else if failed}
    <p class="preview-status" role="status">The preview could not be loaded.</p>
  {:else if !source}
    <p class="preview-status">Loading preview…</p>
  {:else if kind === 'video'}
    <video src={source} controls muted playsinline aria-label={alt}></video>
  {:else}
    <img src={source} {alt} width={item.width} height={item.height} />
  {/if}
{/snippet}

<figure class="creative-preview" data-placement={placement} aria-label={label}>
  {#if placement === 'banner'}
    <!-- A wide banner keeps its real size and scrolls, so the frame must take focus. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="preview-scroll" role="group" aria-label="Banner frame" tabindex="0">
      <div class="preview-banner" style:width="{item.width}px" style:height="{item.height}px">
        {@render media()}
      </div>
    </div>
    <figcaption>Banner frame, {item.width}×{item.height} px</figcaption>
  {:else if placement === 'social'}
    <div class="preview-phone">
      <div class="preview-post-head">
        <span class="preview-avatar" aria-hidden="true"></span>
        <span><strong>{order.provider.display_name}</strong><br />Sponsored</span>
      </div>
      {@render media()}
      {#if item.text}<p class="preview-caption">{item.text}</p>{/if}
    </div>
    <figcaption>Social media post on a phone</figcaption>
  {:else if placement === 'in-app'}
    <div class="preview-phone preview-app">
      <div class="preview-lines" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="preview-ad" style:width={adWidth}>{@render media()}</div>
    </div>
    <figcaption>In-app ad on a phone, {item.width}×{item.height} px</figcaption>
  {:else}
    <div class="preview-plain">{@render media()}</div>
    <figcaption>The file on its own: this order has no frame for it.</figcaption>
  {/if}
</figure>

<style>
  .creative-preview {
    display: grid;
    gap: 6px;
    margin: 0;
    min-width: 0;
  }
  figcaption {
    font-size: 12px;
    color: var(--muted);
  }
  img,
  video {
    display: block;
    max-width: 100%;
    height: auto;
  }
  .preview-status {
    margin: 0;
    padding: 8px;
    font-size: 12px;
    color: var(--muted);
  }
  .preview-scroll {
    overflow: auto;
    max-height: 620px;
    padding: 1px;
  }
  /* The outline sits outside the box, so the frame stays exactly the specified size. */
  .preview-banner {
    outline: 1px dashed var(--muted);
    background: var(--surface);
    overflow: hidden;
  }
  .preview-banner img,
  .preview-banner video {
    max-width: none;
    width: 100%;
    height: 100%;
  }
  .preview-phone {
    width: 100%;
    max-width: 340px;
    border: 10px solid var(--night);
    border-radius: 32px;
    background: #fff;
    overflow: hidden;
  }
  .preview-phone img,
  .preview-phone video {
    width: 100%;
  }
  .preview-post-head {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 12px;
    font-size: 12px;
  }
  .preview-avatar {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: var(--line);
  }
  .preview-caption {
    margin: 0;
    padding: 10px 12px 16px;
    font-size: 13px;
    white-space: pre-line;
    overflow-wrap: anywhere;
  }
  .preview-app {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 560px;
  }
  .preview-lines {
    display: grid;
    gap: 10px;
    padding: 24px 16px;
  }
  .preview-lines span {
    height: 12px;
    border-radius: 6px;
    background: var(--line);
  }
  .preview-lines span:last-child {
    width: 60%;
  }
  .preview-ad {
    align-self: center;
  }
  .preview-plain {
    max-width: 480px;
  }
</style>
