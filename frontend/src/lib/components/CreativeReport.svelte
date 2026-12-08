<script lang="ts">
  import type { CreativeCheck } from '#lib/orders/api.ts';

  // FR-123: every check of a creative with its actual and allowed value.
  let { checks }: { checks: CreativeCheck[] } = $props();
</script>

<ul class="creative-report">
  {#each checks as check (check.name)}
    <li class:failed={!check.passed}>
      <strong>{check.passed ? 'Passed' : 'Failed'}: {check.label}</strong>
      <span>{check.actual}, allowed {check.allowed}</span>
    </li>
  {/each}
</ul>
