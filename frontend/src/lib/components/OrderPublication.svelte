<script lang="ts">
  import { formatMoment, type Order } from '#lib/orders/api.ts';
  import { fetchPublication, type Publication } from '#lib/orders/publication.ts';

  // FR-127 (ADY-059): the link where the provider says the ad was published, and what the
  // check found. Warnings are shown to the customer; they never block accepting the work.
  let { order }: { order: Order } = $props();

  let publication: Publication | null = $state(null);

  // Only the order's identity and state matter: submitting again changes the state and so
  // loads the new result, but a refresh of the same order does not.
  const key = $derived(['in_review', 'done', 'disputed'].includes(order.status) ? order.id : null);
  const stateKey = $derived(`${key}:${order.status}:${order.review_started_at}`);

  $effect(() => {
    const wanted = stateKey;
    const id = key;
    publication = null;
    if (!id) return;
    fetchPublication(id).then((result) => {
      if (stateKey !== wanted) return;
      // Most orders have no link: a missing or unreadable result simply shows nothing.
      if (result.ok) publication = result.value;
    });
  });
</script>

{#if publication}
  <section class="order-panel" aria-label="Publication">
    <h2 class="account-title">Where the ad was published</h2>
    <p class="field-hint">
      <a href={publication.url} target="_blank" rel="noopener noreferrer nofollow"
        >{publication.url}</a
      >
      · checked {formatMoment(publication.checked_at)}
    </p>
    {#if publication.warnings.length}
      <div class="form-alert publication-warning" role="status">
        <strong>Check before you accept</strong>
        <ul>
          {#each publication.warnings as warning (warning.code)}
            <li>{warning.message}</li>
          {/each}
        </ul>
        <p>This is only a warning. You can still accept the work or ask for changes.</p>
      </div>
    {:else}
      <p class="field-hint" role="status">
        The page opens and its domain matches a website the provider verified{publication.matched_domain
          ? ` (${publication.matched_domain})`
          : ''}.
      </p>
    {/if}
  </section>
{/if}
