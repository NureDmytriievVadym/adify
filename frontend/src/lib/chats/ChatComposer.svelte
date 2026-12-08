<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';

  let { onsend }: { onsend: (text: string, files: File[]) => Promise<string | null> } = $props();
  const id = $props.id();
  let text = $state('');
  let files = $state<File[]>([]);
  let sending = $state(false);
  let error = $state<string | null>(null);
  let imageInput = $state<HTMLInputElement>();
  let fileInput = $state<HTMLInputElement>();

  function selectFiles(input: HTMLInputElement) {
    const selected = Array.from(input.files ?? []);
    input.value = '';
    if (!selected.length) return;
    if (files.length + selected.length > 5) {
      error = 'Attach at most 5 files.';
      return;
    }
    const invalid = selected.find((file) => file.size === 0 || file.size > 10 * 1024 * 1024);
    if (invalid) {
      error =
        invalid.size === 0
          ? `${invalid.name}: this file is empty.`
          : `${invalid.name}: maximum size is 10 MB.`;
      return;
    }
    error = null;
    files = [...files, ...selected];
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (sending || (!text.trim() && !files.length)) return;
    sending = true;
    error = await onsend(text.trim(), files);
    if (error === null) {
      text = '';
      files = [];
    }
    sending = false;
  }
</script>

<form class="composer" onsubmit={submit}>
  {#if files.length}
    <ul class="selected-files" aria-label="Selected attachments">
      {#each files as file, index (index)}
        <li>
          <span>{file.name}</span>
          <button
            type="button"
            aria-label={`Remove ${file.name}`}
            disabled={sending}
            onclick={() => {
              files = files.filter((_, i) => i !== index);
              error = null;
            }}
          >
            <Icon name="close" size={15} />
          </button>
        </li>
      {/each}
    </ul>
  {/if}
  {#if error}<div class="field-error" role="alert">{error}</div>{/if}
  <div class="composer-row">
    <input
      type="file"
      accept="image/*"
      multiple
      hidden
      bind:this={imageInput}
      onchange={(event) => selectFiles(event.currentTarget)}
    />
    <input
      type="file"
      multiple
      hidden
      bind:this={fileInput}
      onchange={(event) => selectFiles(event.currentTarget)}
    />
    <button
      type="button"
      class="composer-icon"
      aria-label="Attach image"
      title="Attach image"
      disabled={sending}
      onclick={() => imageInput?.click()}><Icon name="image" size={22} /></button
    >
    <button
      type="button"
      class="composer-icon"
      aria-label="Attach file"
      title="Attach file"
      disabled={sending}
      onclick={() => fileInput?.click()}><Icon name="paperclip" size={22} /></button
    >
    <label for={id} class="visually-hidden">Message</label>
    <textarea
      {id}
      bind:value={text}
      rows={1}
      maxlength={4000}
      placeholder="Write a message…"
      readonly={sending}></textarea>
    <button
      type="submit"
      class="composer-icon send"
      aria-label={sending ? 'Sending message' : 'Send message'}
      title="Send message"
      disabled={sending || (!text.trim() && !files.length)}
    >
      <Icon name="send" size={21} />
    </button>
  </div>
</form>

<style>
  .composer {
    display: grid;
    gap: 8px;
    padding: 8px clamp(8px, 2vw, 18px);
    border-top: 1px solid var(--line);
    background: var(--surface);
  }

  .composer-row {
    display: grid;
    grid-template-columns: auto auto minmax(0, 1fr) auto;
    align-items: center;
    gap: clamp(2px, 1vw, 8px);
  }

  textarea {
    width: 100%;
    min-width: 0;
    min-height: 42px;
    max-height: 6rem;
    padding: 10px 6px;
    resize: none;
    field-sizing: content;
    border: 0;
    border-radius: 5px;
    background: transparent;
    color: var(--ink);
    font: inherit;
  }

  .composer-icon,
  .selected-files button {
    display: grid;
    place-items: center;
    border: 0;
    background: transparent;
    color: var(--ink);
    cursor: pointer;
  }

  .composer-icon {
    width: 40px;
    height: 40px;
    padding: 0;
    border-radius: 50%;
  }

  .composer-icon:hover:enabled {
    background: var(--paper);
  }

  .send,
  .send:hover:enabled {
    background: var(--night);
    color: #fff;
  }

  .send:hover:enabled {
    filter: brightness(1.25);
  }

  .composer-icon:disabled,
  .selected-files button:disabled {
    cursor: default;
    opacity: 0.48;
  }

  .selected-files {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .selected-files li {
    display: flex;
    align-items: center;
    min-width: 0;
    max-width: 100%;
    padding-inline-start: 8px;
    border: 1px solid var(--line);
    border-radius: 5px;
    font-size: 12px;
  }

  .selected-files span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .selected-files button {
    flex: 0 0 28px;
    height: 28px;
    padding: 0;
  }
</style>
