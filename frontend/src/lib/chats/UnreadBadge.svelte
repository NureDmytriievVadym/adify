<script lang="ts">
  let { count }: { count: number } = $props();
</script>

{#if count > 0}
  <span class="unread-badge" aria-hidden="true">{count > 99 ? '99+' : count}</span>
{/if}

<style>
  .unread-badge {
    display: inline-grid;
    place-items: center;
    flex-shrink: 0;
    min-width: 17px;
    height: 17px;
    padding-inline: 4px;
    border-radius: 999px;
    background: #b42318;
    color: #fff;
    font-size: 10px;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
</style>
