// carveword.js — the Carving word (DESIGN.md §8.1, WS-4 contract sheet).
//
// The autosave state, always in words: there is no state in which the app
// is silent about the whereabouts of the user's words. Every engine state
// maps to one exact wording and one tone; an unknown or unrecognised state
// renders the `failed` wording rather than nothing.
//
// Vanilla ES module, no dependencies. Usable in the browser and in Node.

/**
 * The engine states (WS-2's vocabulary, consumed here), in contract order.
 * @type {readonly string[]}
 */
export const CARVE_STATES = Object.freeze([
  'settled',
  'carving',
  'dirty',
  'held',
  'two-carvers',
  'failed',
]);

// The §8.1 wordings, verbatim. `settled` is built dynamically because it
// carries the carve time (see wordFor).
const FAILED_WORD = Object.freeze({
  tone: 'blood',
  text: 'The carving failed — your words are held. Try again',
});

const STATIC_WORDS = Object.freeze({
  carving: Object.freeze({ tone: 'pulse', text: 'Carving…' }),
  dirty: Object.freeze({ tone: 'plain', text: 'Carving soon…' }),
  held: Object.freeze({
    tone: 'gold',
    text: 'Held in cache — will carve when the hall answers',
  }),
  'two-carvers': Object.freeze({
    tone: 'gold',
    text: 'Two carvers — see the Stone Row',
  }),
  failed: FAILED_WORD,
});

/**
 * Map an engine state to its Carving word.
 *
 * @param {string} state - one of CARVE_STATES; anything else falls back
 *   to the `failed` wording (never silence).
 * @param {object} [ctx] - context for the wording. For `settled`,
 *   `ctx.time` is the carve time as HH:MM:SS, rendered after "Carved ᛫ ".
 * @returns {{tone: string, text: string}} a fresh object on every call.
 */
export function wordFor(state, ctx = {}) {
  const context = ctx ?? {};
  if (state === 'settled') {
    return { tone: 'moss', text: 'Carved ᛫ ' + (context.time ?? '') };
  }
  const word = STATIC_WORDS[state];
  if (word) {
    return { tone: word.tone, text: word.text };
  }
  // Unknown / unrecognised state: never silence — the failed wording.
  return { tone: FAILED_WORD.tone, text: FAILED_WORD.text };
}

// Normalise whatever a state source hands us into {state, ctx}.
// Accepted shapes:
//   'settled'                          -> {state: 'settled', ctx: {}}
//   {state, ctx}                       -> as-is (ctx defaults to {})
//   {state, time, ...rest}            -> {state, ctx: {time, ...rest}}
//   null / undefined                   -> {state: undefined, ctx: {}}
//     (which wordFor renders as the failed wording)
function normaliseSnapshot(snapshot) {
  if (typeof snapshot === 'string') {
    return { state: snapshot, ctx: {} };
  }
  if (snapshot && typeof snapshot === 'object') {
    if (snapshot.ctx && typeof snapshot.ctx === 'object') {
      return { state: snapshot.state, ctx: snapshot.ctx };
    }
    const { state, ...rest } = snapshot;
    return { state, ctx: rest };
  }
  return { state: undefined, ctx: {} };
}

/**
 * CarveWord — binds an abstract render target to a state source.
 *
 * Target:  { setText(text), setTone(tone) }  (kept abstract for Node tests;
 *           a DOM adapter supplies these in the browser.)
 * Source:  { getState(), subscribe(fn) }    where getState() returns a
 *           snapshot (see normaliseSnapshot) and subscribe(fn) registers
 *           fn for change notifications. If subscribe returns a function,
 *           it is treated as an unsubscribe handle and used by dispose().
 *
 * Renders immediately on construction and again on every change
 * notification. If a notification carries a snapshot argument it is used;
 * otherwise the source is re-read via getState().
 */
export class CarveWord {
  constructor(target, source) {
    if (
      !target ||
      typeof target.setText !== 'function' ||
      typeof target.setTone !== 'function'
    ) {
      throw new TypeError('CarveWord: target must provide setText(text) and setTone(tone)');
    }
    if (
      !source ||
      typeof source.getState !== 'function' ||
      typeof source.subscribe !== 'function'
    ) {
      throw new TypeError('CarveWord: source must provide getState() and subscribe(fn)');
    }
    this.target = target;
    this.source = source;
    this._unsubscribe = null;
    this._disposed = false;
    this._onChange = (snapshot) => {
      if (this._disposed) return;
      if (snapshot !== undefined) {
        this._renderSnapshot(snapshot);
      } else {
        this.render();
      }
    };
    // Render first, so the word is present even before any change, then
    // follow the source.
    this.render();
    const maybeUnsubscribe = source.subscribe(this._onChange);
    if (typeof maybeUnsubscribe === 'function') {
      this._unsubscribe = maybeUnsubscribe;
    }
  }

  _renderSnapshot(snapshot) {
    const { state, ctx } = normaliseSnapshot(snapshot);
    const { tone, text } = wordFor(state, ctx);
    this.target.setTone(tone);
    this.target.setText(text);
  }

  /** Re-read the source and render its current state. */
  render() {
    this._renderSnapshot(this.source.getState());
  }

  /**
   * Stop following the source, if its subscribe() returned an
   * unsubscribe handle. Safe to call more than once.
   */
  dispose() {
    this._disposed = true;
    if (this._unsubscribe) {
      this._unsubscribe();
      this._unsubscribe = null;
    }
  }
}

/**
 * FixtureSource — a development state source, the pre-WS-2 stand-in.
 *
 * This is NOT the carving engine. It exists so WS-4 can be built and
 * exercised before WS-2's engine lands: it simply holds a state and
 * notifies subscribers when set() is called. Fixture-driven proof is
 * prep, not the engine gate — when WS-2's engine passes its gate, the
 * seam is re-pointed at the real source and this class is used only
 * in tests and development.
 *
 * getState() returns {state, ctx}. subscribe(fn) registers fn, calls it
 * with the new {state, ctx} snapshot on every set(), and returns an
 * unsubscribe function.
 */
export class FixtureSource {
  constructor(state = 'settled', ctx = {}) {
    this._state = state;
    this._ctx = { ...(ctx ?? {}) };
    this._subscribers = new Set();
  }

  getState() {
    return { state: this._state, ctx: { ...this._ctx } };
  }

  set(state, ctx = {}) {
    this._state = state;
    this._ctx = { ...(ctx ?? {}) };
    const snapshot = this.getState();
    // Copy the set so a subscriber may unsubscribe during notification.
    for (const fn of [...this._subscribers]) {
      fn(snapshot);
    }
  }

  subscribe(fn) {
    if (typeof fn !== 'function') {
      throw new TypeError('FixtureSource.subscribe: fn must be a function');
    }
    this._subscribers.add(fn);
    return () => {
      this._subscribers.delete(fn);
    };
  }
}
