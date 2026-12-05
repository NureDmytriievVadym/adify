<script lang="ts">
  import { onMount } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import type { MessageAttachment } from './messages.ts';

  let {
    attachment,
    fetchFile,
  }: {
    attachment: MessageAttachment;
    fetchFile: (id: string, signal?: AbortSignal) => Promise<Blob | null>;
  } = $props();
  const isImage = $derived(attachment.content_type.startsWith('image/'));
  let button: HTMLButtonElement;
  let preview = $state<string | null>(null);
  let downloading = $state(false);
  let error = $state(false);

  onMount(() => {
    if (!isImage) return;
    const controller = new AbortController();
    const observer = new IntersectionObserver(async ([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      const blob = await fetchFile(attachment.id, controller.signal);
      if (blob && !controller.signal.aborted) preview = URL.createObjectURL(blob);
    });
    observer.observe(button);
    return () => {
      observer.disconnect();
      controller.abort();
      if (preview) URL.revokeObjectURL(preview);
    };
  });

  async function download() {
    downloading = true;
    error = false;
    const blob = await fetchFile(attachment.id);
    downloading = false;
    if (!blob) {
      error = true;
      return;
    }
    const href = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = href;
    anchor.download = attachment.filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }
</script>

<div class="attachment">
  <button
    type="button"
    class:photo={isImage}
    bind:this={button}
    onclick={download}
    aria-label={`Download ${attachment.filename}`}
    title={attachment.filename}
    disabled={downloading}
  >
    {#if preview}
      <img src={preview} alt="" />
    {:else}
      <Icon name={isImage ? 'image' : 'paperclip'} size={18} />
      <span>{attachment.filename}</span>
    {/if}
  </button>
  {#if error}<span class="field-error" role="alert">Could not download the file.</span>{/if}
</div>

<style>
  .attachment {
    min-width: 0;
  }

  button {
    display: flex;
    align-items: center;
    gap: 6px;
    max-width: 100%;
    padding: 5px 7px;
    border: 1px solid var(--line);
    border-radius: 5px;
    background: var(--surface);
    color: var(--ink);
    cursor: pointer;
    font: inherit;
    font-size: 13px;
    text-align: left;
  }

  button:hover {
    border-color: var(--accent);
  }

  button span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  button > :global(svg) {
    flex: none;
  }

  .photo {
    justify-content: center;
    width: 14rem;
    height: 8rem;
    overflow: hidden;
  }

  .photo img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
</style>
