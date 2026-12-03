<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';

  let { value, label }: { value: string; label: string } = $props();
  let feedback = $state<{ value: string; copied: boolean } | null>(null);
  const result = $derived(feedback?.value === value ? feedback.copied : null);

  $effect(() => {
    const current = feedback;
    if (!current?.copied) return;
    const timeout = setTimeout(() => {
      if (feedback === current) feedback = null;
    }, 1500);
    return () => clearTimeout(timeout);
  });

  async function copy() {
    const id = value;
    try {
      await navigator.clipboard.writeText(id);
      feedback = { value: id, copied: true };
    } catch {
      feedback = { value: id, copied: false };
    }
  }
</script>

<span class="identifier">
  <code>{value}</code>
  <button
    type="button"
    aria-label={`Copy ${label}`}
    title={result ? 'ID copied' : `Copy ${label}`}
    onclick={copy}
  >
    <Icon name={result ? 'check' : 'copy'} size={16} />
  </button>
  <span class:visually-hidden={result !== false} role="status">
    {result === true ? 'ID copied' : result === false ? 'Could not copy ID' : ''}
  </span>
</span>

<style>
  .identifier {
    display: inline-flex;
    align-items: center;
    max-width: 100%;
    gap: 4px;
  }

  code {
    min-width: 0;
    font-family: monospace;
    overflow-wrap: anywhere;
    user-select: all;
  }

  button {
    display: grid;
    flex: none;
    place-items: center;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 0;
    border-radius: 3px;
    background: transparent;
    color: var(--ink);
    cursor: pointer;
  }

  button:hover {
    background: var(--surface);
  }
</style>
