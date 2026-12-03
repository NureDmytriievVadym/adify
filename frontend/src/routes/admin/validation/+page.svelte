<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { isAdministratorRole, type LoadResult } from '#lib/catalog/request.ts';
  import {
    addCharacter,
    addWord,
    characterLabel,
    checkFile,
    checkText,
    fetchRules,
    removeCharacter,
    removeWord,
    type CheckResult,
    type ProhibitedCharacter,
    type ProhibitedWord,
    type ValidationRules,
  } from '#lib/validation/rules.ts';

  // FR-121, FR-122, FR-116: words and characters listings and creatives must not contain.

  type Outcome = { kind: 'saved' | 'error'; text: string } | null;

  let loaded = $state<LoadResult<ValidationRules> | null>(null);
  let words = $state<ProhibitedWord[]>([]);
  let characters = $state<ProhibitedCharacter[]>([]);

  let word = $state('');
  let wordError = $state('');
  let wordOutcome = $state<Outcome>(null);
  let character = $state('');
  let characterError = $state('');
  let characterOutcome = $state<Outcome>(null);
  let busy = $state(false);

  let sample = $state('');
  let sampleError = $state('');
  let files = $state<FileList>();
  let fileError = $state('');
  let checking = $state(false);
  let result = $state<{ subject: string; value: CheckResult } | null>(null);
  let checkMessage = $state('');

  let wordInput = $state<HTMLInputElement>();
  let characterInput = $state<HTMLInputElement>();
  let resultBox = $state<HTMLElement>();

  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(isAdministratorRole(session.account?.role));

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    loaded = null;
    fetchRules().then((answer) => {
      loaded = answer;
      if (answer.ok) {
        words = answer.value.words;
        characters = answer.value.characters;
      }
    });
  });

  const firstError = (fieldErrors: Record<string, string>, message?: string) =>
    Object.values(fieldErrors)[0] ?? message ?? 'Try again.';

  async function submitWord(event: SubmitEvent) {
    event.preventDefault();
    wordError = '';
    wordOutcome = null;
    if (!word.trim()) {
      wordError = 'Enter a word or phrase.';
      return wordInput?.focus();
    }
    busy = true;
    const answer = await addWord(word);
    busy = false;
    if (!answer.ok) {
      wordError = firstError(answer.fieldErrors, answer.message);
      return wordInput?.focus();
    }
    words = [...words, answer.value].sort((a, b) => a.word.localeCompare(b.word));
    word = '';
    wordOutcome = {
      kind: 'saved',
      text: `“${answer.value.word}” is prohibited in listings and creatives from now on.`,
    };
    wordInput?.focus();
  }

  async function dropWord(item: ProhibitedWord) {
    busy = true;
    wordOutcome = null;
    const answer = await removeWord(item.id);
    busy = false;
    if (!answer.ok) {
      wordOutcome = { kind: 'error', text: firstError(answer.fieldErrors, answer.message) };
      return;
    }
    words = words.filter((entry) => entry.id !== item.id);
    wordOutcome = { kind: 'saved', text: `“${item.word}” is allowed again.` };
    await tick();
    wordInput?.focus();
  }

  async function submitCharacter(event: SubmitEvent) {
    event.preventDefault();
    characterError = '';
    characterOutcome = null;
    if (!character) {
      characterError = 'Paste a character, or type its code point such as U+200B.';
      return characterInput?.focus();
    }
    busy = true;
    const answer = await addCharacter(character);
    busy = false;
    if (!answer.ok) {
      characterError = firstError(answer.fieldErrors, answer.message);
      return characterInput?.focus();
    }
    characters = [...characters, answer.value].sort((a, b) =>
      a.code_point.localeCompare(b.code_point, 'en', { numeric: true }),
    );
    character = '';
    characterOutcome = {
      kind: 'saved',
      text: `${characterLabel(answer.value)} is prohibited in listings and creatives from now on.`,
    };
    characterInput?.focus();
  }

  async function dropCharacter(item: ProhibitedCharacter) {
    busy = true;
    characterOutcome = null;
    const answer = await removeCharacter(item.id);
    busy = false;
    if (!answer.ok) {
      characterOutcome = { kind: 'error', text: firstError(answer.fieldErrors, answer.message) };
      return;
    }
    characters = characters.filter((entry) => entry.id !== item.id);
    characterOutcome = { kind: 'saved', text: `${characterLabel(item)} is allowed again.` };
    await tick();
    characterInput?.focus();
  }

  async function showResult(subject: string, answer: Awaited<ReturnType<typeof checkText>>) {
    checking = false;
    if (!answer.ok) {
      checkMessage = firstError(answer.fieldErrors, answer.message);
      result = null;
    } else {
      result = { subject, value: answer.value };
    }
    await tick();
    resultBox?.focus();
  }

  async function submitSample(event: SubmitEvent) {
    event.preventDefault();
    sampleError = '';
    checkMessage = '';
    if (!sample.trim()) {
      sampleError = 'Enter some text to check.';
      return;
    }
    checking = true;
    showResult('The text', await checkText(sample));
  }

  async function submitFile(event: SubmitEvent) {
    event.preventDefault();
    fileError = '';
    checkMessage = '';
    const file = files?.[0];
    if (!file) {
      fileError = 'Choose a file to check.';
      return;
    }
    checking = true;
    showResult(file.name, await checkFile(file));
  }
</script>

<svelte:head><title>Validation rules — Adify</title></svelte:head>

<div class="container page-content register-page validation-admin-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Validation<br /><span>rules.</span></h1>
    <p>
      Words and characters that listings and creatives must not contain. A change applies to the
      next listing saved and the next creative uploaded; published listings are not re-checked.
      Every change is recorded in the audit log.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to manage the validation rules.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can manage the validation rules.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the rules…</p>
  {:else if !loaded.ok}
    <section class="register-card" role="alert">
      <h2 class="account-title">
        {loaded.reason === 'forbidden' ? 'Administrators only' : 'Something went wrong'}
      </h2>
      <p class="field-hint">{loaded.message}</p>
    </section>
  {:else}
    <div class="validation-admin-columns">
      <section class="register-card" aria-labelledby="words-title">
        <h2 id="words-title" class="account-title">Prohibited words</h2>
        <form class="rule-add" novalidate onsubmit={submitWord}>
          <div class="form-field">
            <label for="prohibited-word">Word or phrase</label>
            <input
              id="prohibited-word"
              name="word"
              maxlength="60"
              autocomplete="off"
              bind:this={wordInput}
              bind:value={word}
              aria-invalid={wordError ? 'true' : undefined}
              aria-describedby={['prohibited-word-hint', wordError && 'prohibited-word-error']
                .filter(Boolean)
                .join(' ')}
            />
            <p class="field-hint" id="prohibited-word-hint">
              Matched as a whole word in any letter case: “casino” rejects “Casino night” and
              “online-casino”, but not “casinos”. Add other forms separately.
            </p>
            {#if wordError}<p class="field-error" id="prohibited-word-error">{wordError}</p>{/if}
          </div>
          <button class="button button-dark button-small" type="submit" disabled={busy}
            >Add word</button
          >
        </form>
        {#if wordOutcome}
          <p
            class={wordOutcome.kind === 'error' ? 'form-alert' : 'category-admin-notice'}
            role={wordOutcome.kind === 'error' ? 'alert' : 'status'}
          >
            {wordOutcome.text}
          </p>
        {/if}
        {#if words.length}
          <ul class="rule-list" aria-label="Prohibited words">
            {#each words as item (item.id)}
              <li>
                <span>{item.word}</span>
                <button
                  class="text-button rule-remove"
                  type="button"
                  disabled={busy}
                  onclick={() => dropWord(item)}
                  >Remove<span class="visually-hidden"> {item.word}</span></button
                >
              </li>
            {/each}
          </ul>
        {:else}
          <p class="field-hint">No prohibited words yet.</p>
        {/if}
      </section>

      <section class="register-card" aria-labelledby="characters-title">
        <h2 id="characters-title" class="account-title">Prohibited characters</h2>
        <form class="rule-add" novalidate onsubmit={submitCharacter}>
          <div class="form-field">
            <label for="prohibited-character">Character or code point</label>
            <input
              id="prohibited-character"
              name="character"
              maxlength="20"
              autocomplete="off"
              spellcheck="false"
              placeholder="U+200B"
              bind:this={characterInput}
              bind:value={character}
              aria-invalid={characterError ? 'true' : undefined}
              aria-describedby={[
                'prohibited-character-hint',
                characterError && 'prohibited-character-error',
              ]
                .filter(Boolean)
                .join(' ')}
            />
            <p class="field-hint" id="prohibited-character-hint">
              Paste the character, or type its code point: U+200B is a zero-width space. Letters,
              digits, spaces, and line breaks cannot be prohibited.
            </p>
            {#if characterError}
              <p class="field-error" id="prohibited-character-error">{characterError}</p>
            {/if}
          </div>
          <button class="button button-dark button-small" type="submit" disabled={busy}
            >Add character</button
          >
        </form>
        {#if characterOutcome}
          <p
            class={characterOutcome.kind === 'error' ? 'form-alert' : 'category-admin-notice'}
            role={characterOutcome.kind === 'error' ? 'alert' : 'status'}
          >
            {characterOutcome.text}
          </p>
        {/if}
        {#if characters.length}
          <ul class="rule-list" aria-label="Prohibited characters">
            {#each characters as item (item.id)}
              <li>
                <span
                  >{#if item.visible}<span class="rule-glyph" aria-hidden="true"
                      >{item.character}</span
                    >{/if}<code>{item.code_point}</code>
                  {item.name}</span
                >
                <button
                  class="text-button rule-remove"
                  type="button"
                  disabled={busy}
                  onclick={() => dropCharacter(item)}
                  >Remove<span class="visually-hidden"> {item.code_point} {item.name}</span></button
                >
              </li>
            {/each}
          </ul>
        {:else}
          <p class="field-hint">No prohibited characters yet.</p>
        {/if}
      </section>
    </div>

    <section class="register-card validation-admin-check" aria-labelledby="check-title">
      <h2 id="check-title" class="account-title">Try the rules</h2>
      <p class="field-hint">
        Run the check that listings and creative uploads get on a sample. Nothing is stored.
      </p>
      <form class="rule-add" novalidate onsubmit={submitSample}>
        <div class="form-field">
          <label for="sample-text">Sample text</label>
          <textarea
            id="sample-text"
            name="text"
            maxlength="20000"
            bind:value={sample}
            aria-invalid={sampleError ? 'true' : undefined}
            aria-describedby={sampleError ? 'sample-text-error' : undefined}></textarea>
          {#if sampleError}<p class="field-error" id="sample-text-error">{sampleError}</p>{/if}
        </div>
        <button class="button button-outline button-small" type="submit" disabled={checking}
          >Check text</button
        >
      </form>
      <form class="rule-add" novalidate onsubmit={submitFile}>
        <div class="form-field">
          <label for="sample-file">Sample creative</label>
          <input
            id="sample-file"
            name="file"
            type="file"
            bind:files
            aria-invalid={fileError ? 'true' : undefined}
            aria-describedby={['sample-file-hint', fileError && 'sample-file-error']
              .filter(Boolean)
              .join(' ')}
          />
          <p class="field-hint" id="sample-file-hint">
            The file name and the text of plain-text, HTML, or SVG files are checked. Images,
            videos, and PDFs are checked by name only.
          </p>
          {#if fileError}<p class="field-error" id="sample-file-error">{fileError}</p>{/if}
        </div>
        <button class="button button-outline button-small" type="submit" disabled={checking}
          >Check file</button
        >
      </form>
      <div class="check-result" role="status" tabindex="-1" bind:this={resultBox}>
        {#if checkMessage}
          <p class="form-alert">{checkMessage}</p>
        {:else if result?.value.passed}
          <p class="category-admin-notice">
            <Icon name="check" size={16} />
            {result.subject} passes: no prohibited words or characters.
          </p>
        {:else if result}
          <div class="form-alert">
            <p>{result.subject} would be rejected:</p>
            <ul>
              {#each result.value.problems as problem, index (index)}<li>{problem.msg}</li>{/each}
            </ul>
          </div>
        {/if}
      </div>
    </section>
  {/if}
</div>
