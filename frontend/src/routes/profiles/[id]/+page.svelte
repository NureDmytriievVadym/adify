<script lang="ts">
  import { page } from '$app/state';
  import ProfilePage from './ProfilePage.svelte';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
</script>

<ProfilePage {data} showRating={page.url.searchParams.get('tab') === 'rating'} />
