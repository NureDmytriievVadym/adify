<script lang="ts">
  import { tick } from 'svelte';
  import { goto } from '$app/navigation';
  import Icon from '#lib/components/Icon.svelte';
  import { signIn } from '#lib/accounts/session.svelte.ts';
  import { PRIVACY_SLUG, TERMS_SLUG } from '#lib/legal/policies.ts';
  import {
    registerAccount,
    formatPhoneInput,
    UKRAINIAN_PHONE_MASK,
    UKRAINIAN_PHONE_PREFIX,
    validateRegistration,
    type Account,
    type FieldErrors,
    type RegistrationField,
    type RegistrationInput,
  } from '#lib/accounts/registration.ts';

  const order: RegistrationField[] = ['role', 'display_name', 'email', 'phone', 'password'];
  const roles = [
    {
      value: 'customer',
      title: 'Customer',
      description: 'Find placements and order advertising for your brand.',
    },
    {
      value: 'provider',
      title: 'Provider',
      description: 'Offer your advertising space or services to customers.',
    },
  ] as const;

  let input: RegistrationInput = $state({
    display_name: '',
    email: '',
    phone: UKRAINIAN_PHONE_MASK,
    role: '',
    password: '',
  });
  let errors: FieldErrors = $state({});
  // ADY-047-T4: the terms and the privacy policy must be accepted to create an account.
  let accepted = $state(false);
  let consentError = $state('');
  let message = $state('');
  let submitting = $state(false);
  let account: Account | null = $state(null);
  let form: HTMLFormElement | undefined = $state();

  const describedBy = (field: RegistrationField, hint = false) =>
    [hint && `${field}-hint`, errors[field] && `${field}-error`].filter(Boolean).join(' ') ||
    undefined;

  function phoneDigitsBeforeCursor(value: string, cursor: number): number {
    let digits = value.slice(0, cursor).replace(/\D/g, '');
    if (digits.startsWith('380')) digits = digits.slice(3);
    else if (value.trimStart().startsWith('+')) digits = '';
    else if (digits.startsWith('0')) digits = digits.slice(1);
    return digits.length;
  }

  function phoneCursorPosition(value: string, digitCount: number): number {
    if (digitCount === 0) return UKRAINIAN_PHONE_PREFIX.length;
    let seen = 0;
    for (let index = 0; index < value.length; index += 1) {
      if (/\d/.test(value[index])) seen += 1;
      if (seen === digitCount + 3) return index + 1;
    }
    return value.length;
  }

  function updatePhone(event: Event & { currentTarget: HTMLInputElement }) {
    const field = event.currentTarget;
    const digitsBeforeCursor = phoneDigitsBeforeCursor(
      field.value,
      field.selectionStart ?? field.value.length,
    );
    const formatted = formatPhoneInput(field.value);
    input.phone = formatted;
    field.value = formatted;
    const cursor = phoneCursorPosition(formatted, digitsBeforeCursor);
    field.setSelectionRange(cursor, cursor);
  }

  function keepPhonePrefix(event: KeyboardEvent & { currentTarget: HTMLInputElement }) {
    const field = event.currentTarget;
    const start = field.selectionStart ?? 0;
    const end = field.selectionEnd ?? start;
    const selectsAll = start === 0 && end === field.value.length;
    if (selectsAll) return;

    if (
      (start < UKRAINIAN_PHONE_PREFIX.length && end > 0) ||
      (start <= UKRAINIAN_PHONE_PREFIX.length &&
        (event.key === 'Backspace' || event.key === 'Home' || event.key === 'ArrowLeft'))
    ) {
      event.preventDefault();
      field.setSelectionRange(UKRAINIAN_PHONE_PREFIX.length, UKRAINIAN_PHONE_PREFIX.length);
    }
  }

  function placePhoneCursorAfterPrefix(event: Event & { currentTarget: HTMLInputElement }) {
    const field = event.currentTarget;
    if (
      field.value === UKRAINIAN_PHONE_MASK ||
      (field.selectionStart ?? 0) < UKRAINIAN_PHONE_PREFIX.length
    ) {
      field.setSelectionRange(UKRAINIAN_PHONE_PREFIX.length, UKRAINIAN_PHONE_PREFIX.length);
    }
  }

  async function focusFirstError() {
    await tick();
    const field = order.find((name) => errors[name]) ?? (consentError ? 'accepted_terms' : null);
    if (field) form?.querySelector<HTMLInputElement>(`[name="${field}"]`)?.focus();
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    message = '';
    errors = validateRegistration(input);
    consentError = accepted ? '' : 'Accept the terms of service and the privacy policy to continue';
    if (Object.keys(errors).length > 0 || consentError) return focusFirstError();

    submitting = true;
    const result = await registerAccount(input);
    if (result.ok) {
      // REF-003: sign the new user in right away. If that fails, the account still exists,
      // so fall back to the welcome card with a link to sign in.
      const signedIn = await signIn(input.email, input.password);
      submitting = false;
      if (signedIn.ok) return goto('/account');
      account = result.account;
      return;
    }
    submitting = false;
    errors = result.fieldErrors;
    message = result.message ?? '';
    await focusFirstError();
  }
</script>

<svelte:head
  ><title>Create an account — Adify</title><meta
    name="description"
    content="Register a customer or provider account on Adify, the internet advertising marketplace for Ukraine."
  /></svelte:head
>

<div class="container page-content register-page">
  <div class="page-intro">
    <span class="eyebrow">JOIN ADIFY</span>
    <h1>Create your<br /><span>Adify account.</span></h1>
    <p>One account, one role. Choose whether you buy or offer advertising.</p>
  </div>

  {#if account}
    <section class="register-card register-success" role="status" aria-labelledby="success-title">
      <span class="success-mark" aria-hidden="true"><Icon name="check" size={22} /></span>
      <h2 id="success-title">Welcome, {account.display_name}.</h2>
      <p>
        Your {account.role} account for <strong>{account.email}</strong> has been created. We emailed
        a six-digit verification code to it. Sign in to enter the code and verify your phone number; both
        are needed to reveal phone numbers, start chats, create listings, and place orders.
      </p>
      <a class="button button-dark" href="/sign-in">Sign in <Icon name="arrow" /></a>
    </section>
  {:else}
    <form class="register-card" novalidate bind:this={form} onsubmit={submit}>
      {#if message}
        <p class="form-alert" role="alert">{message}</p>
      {/if}

      <fieldset
        class="role-options"
        class:invalid={errors.role}
        aria-describedby={describedBy('role')}
      >
        <legend>I want to join as</legend>
        {#each roles as role (role.value)}
          <label class="role-option">
            <input type="radio" name="role" value={role.value} bind:group={input.role} />
            <span class="role-title">{role.title}</span>
            <span class="role-description">{role.description}</span>
          </label>
        {/each}
        {#if errors.role}<p class="field-error" id="role-error">{errors.role}</p>{/if}
      </fieldset>

      <div class="form-field">
        <label for="display_name">Display name</label>
        <input
          id="display_name"
          name="display_name"
          autocomplete="nickname"
          maxlength="100"
          bind:value={input.display_name}
          aria-invalid={errors.display_name ? 'true' : undefined}
          aria-describedby={describedBy('display_name')}
        />
        {#if errors.display_name}
          <p class="field-error" id="display_name-error">{errors.display_name}</p>
        {/if}
      </div>

      <div class="form-field">
        <label for="email">Email address</label>
        <input
          id="email"
          name="email"
          type="email"
          autocomplete="email"
          bind:value={input.email}
          aria-invalid={errors.email ? 'true' : undefined}
          aria-describedby={describedBy('email', true)}
        />
        <p class="field-hint" id="email-hint">Used to sign in. Never shown to other users.</p>
        {#if errors.email}<p class="field-error" id="email-error">{errors.email}</p>{/if}
      </div>

      <div class="form-field">
        <label for="phone">Phone number</label>
        <input
          id="phone"
          name="phone"
          type="tel"
          autocomplete="tel"
          value={input.phone}
          onkeydown={keepPhonePrefix}
          onfocus={placePhoneCursorAfterPrefix}
          onclick={placePhoneCursorAfterPrefix}
          oninput={updatePhone}
          aria-invalid={errors.phone ? 'true' : undefined}
          aria-describedby={describedBy('phone', true)}
        />
        <p class="field-hint" id="phone-hint">Enter the remaining 9 digits.</p>
        {#if errors.phone}<p class="field-error" id="phone-error">{errors.phone}</p>{/if}
      </div>

      <div class="form-field">
        <label for="password">Password</label>
        <input
          id="password"
          name="password"
          type="password"
          autocomplete="new-password"
          bind:value={input.password}
          aria-invalid={errors.password ? 'true' : undefined}
          aria-describedby={describedBy('password', true)}
        />
        <p class="field-hint" id="password-hint">
          At least 8 characters, including a letter and a digit.
        </p>
        {#if errors.password}<p class="field-error" id="password-error">{errors.password}</p>{/if}
      </div>

      <div class="form-field">
        <label class="consent-option">
          <input
            type="checkbox"
            name="accepted_terms"
            bind:checked={accepted}
            onchange={() => accepted && (consentError = '')}
            aria-invalid={consentError ? 'true' : undefined}
            aria-describedby={consentError ? 'accepted_terms-error' : undefined}
          />
          <span
            >I agree to the
            <a href="/legal/{TERMS_SLUG}" target="_blank" rel="noopener">Terms of service</a>
            and the
            <a href="/legal/{PRIVACY_SLUG}" target="_blank" rel="noopener">Privacy policy</a>.</span
          >
        </label>
        {#if consentError}<p class="field-error" id="accepted_terms-error">{consentError}</p>{/if}
      </div>

      <button class="button button-dark register-submit" type="submit" disabled={submitting}>
        {submitting ? 'Creating account…' : 'Create account'}
        <Icon name="arrow" />
      </button>
    </form>
  {/if}
</div>
