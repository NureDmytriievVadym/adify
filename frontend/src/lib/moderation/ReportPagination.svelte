<script lang="ts">
  import { reportPageSize } from './api.ts';

  let {
    page,
    total,
    onchange,
  }: {
    page: number;
    total: number;
    onchange: (page: number) => void;
  } = $props();
  const lastPage = $derived(Math.max(1, Math.ceil(total / reportPageSize)));
</script>

{#if lastPage > 1 || page > 1}
  <nav class="pagination" aria-label="Reports pagination">
    <button
      class="button button-small button-outline"
      type="button"
      disabled={page <= 1}
      onclick={() => onchange(page - 1)}>Previous</button
    >
    <span class="field-hint" aria-live="polite">Page {page} of {lastPage}</span>
    <button
      class="button button-small button-outline"
      type="button"
      disabled={page >= lastPage}
      onclick={() => onchange(page + 1)}>Next</button
    >
  </nav>
{/if}

<style>
  .pagination {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 12px;
    margin-top: 12px;
  }
</style>
