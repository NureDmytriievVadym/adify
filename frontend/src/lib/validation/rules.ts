import { load, send, type LoadResult, type SendResult } from '#lib/catalog/request.ts';

// FR-121, FR-122, FR-116: the prohibited words and characters that listings and creatives
// must not contain. Every change is audited.

export interface ProhibitedWord {
  id: string;
  /** Stored in lower case with single spaces. */
  word: string;
  created_at: string;
}

export interface ProhibitedCharacter {
  id: string;
  character: string;
  /** "U+200B" */
  code_point: string;
  /** "Zero Width Space" */
  name: string;
  /** False for invisible characters, which are best shown by code point. */
  visible: boolean;
  created_at: string;
}

export interface ValidationRules {
  words: ProhibitedWord[];
  characters: ProhibitedCharacter[];
}

export interface CheckProblem {
  loc: (string | number)[];
  type: string;
  msg: string;
  match: string;
}

export interface CheckResult {
  passed: boolean;
  problems: CheckProblem[];
}

export const fetchRules = (): Promise<LoadResult<ValidationRules>> =>
  load('admin/validation', 'validation rules');

export const addWord = (word: string): Promise<SendResult<ProhibitedWord>> =>
  send('admin/validation/words', 'POST', { word }, 'The word could not be added. Try again.');

export const removeWord = (id: string): Promise<SendResult<undefined>> =>
  send(`admin/validation/words/${id}`, 'DELETE', undefined, 'The word could not be removed.');

export const addCharacter = (character: string): Promise<SendResult<ProhibitedCharacter>> =>
  send(
    'admin/validation/characters',
    'POST',
    { character },
    'The character could not be added. Try again.',
  );

export const removeCharacter = (id: string): Promise<SendResult<undefined>> =>
  send(
    `admin/validation/characters/${id}`,
    'DELETE',
    undefined,
    'The character could not be removed.',
  );

/** The check a listing field gets, on a sample text. Nothing is stored. */
export const checkText = (text: string): Promise<SendResult<CheckResult>> =>
  send('admin/validation/check', 'POST', { text }, 'The text could not be checked. Try again.');

/** The check a creative upload gets (ADY-055), on a sample file. Nothing is stored. */
export const checkFile = (file: File): Promise<SendResult<CheckResult>> =>
  send(
    `admin/validation/check-file?filename=${encodeURIComponent(file.name)}`,
    'POST',
    file,
    'The file could not be checked. Try again.',
  );

/** "U+200B Zero Width Space", led by the character itself when it is visible. */
export const characterLabel = (item: ProhibitedCharacter) =>
  item.visible
    ? `${item.character} — ${item.code_point} ${item.name}`
    : `${item.code_point} ${item.name}`;
