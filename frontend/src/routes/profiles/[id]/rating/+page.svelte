<script lang="ts">
  import ProfilePage from '../ProfilePage.svelte';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
</script>

<ProfilePage {data} showRating />
