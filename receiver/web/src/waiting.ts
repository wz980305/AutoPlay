import { statusHint, type StatusHint } from './status';

/** What the box knows while this page waits for an iPhone (BoxNote, WebHub.kt; review 2026-12-27). A box from before
 *  1.8.5 sends none. */
export interface BoxNote {
  /** iPhones added to the box; absent: not known yet. */
  phones?: number;
  step?: 'calling' | 'joining';
  /** The name of the iPhone step and why are about. */
  phone?: string;
  why?: 'absent' | 'refused' | 'wifi' | 'unpaired';
  lacks?: 'identity' | 'identity-unusable' | 'bluetooth' | 'bluetooth-failed';
  /** CarPlay was ended on the box's own page and waits to be asked for. */
  ended?: boolean;
  hot?: boolean;
  update?: 'available' | 'installing';
}

/** The screen without a picture: keys of i18n.ts, with the iPhone's name where a text has a place for one. */
export interface Screen {
  title: string;
  hint: string | null;
  name: string | null;
  seconds: number | null;
  /** The activity indicator beside the title: something is under way. */
  busy: boolean;
  /** The row that calls the iPhones: there, there and at work (dimmed), or not there. */
  call: 'ready' | 'busy' | null;
  /** The row to the box's own page: what it is for. */
  box: 'boxLink' | 'addPhone';
  boxReady: boolean;
}

/** The box said goodbye before the link went: an upgrade takes minutes, a new start less than one. */
export type Farewell = { why: 'update' | 'restart'; seconds: number } | null;
const UPDATE_LASTS = 300, RESTART_LASTS = 60;

/**
 * Until 1.8.4 the screen said 「等待 iPhone」 and no more, whatever kept the iPhone away; the box said why on a page of
 * its own. The title stays (nothing jumps while the iPhones are called in turn); the line under it is there while the
 * box does something or when somebody has to do something, and says which iPhone. Pure: check-car.mjs asserts it.
 */
export function screenFor(state: string, linkDownSeconds: number, note: BoxNote | null, farewell: Farewell = null): Screen {
  const hint: StatusHint = statusHint(state, linkDownSeconds);
  const plain: Screen = { title: state, hint: hint.key, name: null, seconds: hint.seconds, busy: state !== 'waiting' && state !== 'access',
    call: 'busy', box: 'boxLink', boxReady: hint.boxLink };
  if (state === 'connecting' || state === 'reconnecting') {
    if (farewell?.why === 'update' && farewell.seconds < UPDATE_LASTS) return { ...plain, title: 'updating', hint: 'updatingHint', seconds: null };
    if (farewell?.why === 'restart' && farewell.seconds < RESTART_LASTS) return { ...plain, title: 'restarting', hint: null, seconds: null };
    return plain;
  }
  if (state === 'access') return { ...plain, call: null };
  if (state !== 'waiting') return plain;
  if (!note) return { ...plain, call: null };   // an older box: as it was
  const here: Screen = { ...plain, call: note.step ? 'busy' : 'ready', busy: note.step !== undefined, name: note.phone ?? null };
  if (note.update === 'installing') return { ...here, title: 'updating', hint: 'updatingHint', busy: true, call: 'busy' };
  if (note.lacks === 'identity' || note.lacks === 'identity-unusable')
    return { ...here, title: note.lacks === 'identity' ? 'noIdentity' : 'badIdentity', hint: note.lacks === 'identity' ? 'noIdentityHint' : 'badIdentityHint', busy: false, call: null };
  if (note.lacks === 'bluetooth-failed') return { ...here, title: 'noBluetooth', hint: 'noBluetoothHint', busy: false, call: null };
  if (note.phones === 0) return { ...here, title: 'noPhone', busy: false, call: null, box: 'addPhone' };
  if (note.lacks === 'bluetooth') return { ...here, hint: 'bluetoothHint', busy: true, call: 'busy' };
  if (note.ended && !note.step) return { ...here, title: 'ended' };
  if (note.why === 'unpaired') return { ...here, hint: 'unpairedHint', box: 'addPhone' };
  if (note.step === 'joining' && note.why !== 'wifi') return { ...here, hint: 'joiningHint' };
  if (note.why) return { ...here, hint: note.why === 'absent' && !note.phone ? 'absentAllHint' : `${note.why}Hint` };
  if (note.step === 'calling' && note.phone) return { ...here, hint: 'callingHint' };
  return here;
}
