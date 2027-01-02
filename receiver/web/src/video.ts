import { annexBToAvcc, avcCodecString, VideoCodec, type VideoConfigMessage, type VideoFrameMessage } from './protocol';

interface DecoderState {
  decoder: VideoDecoder;
  config: VideoDecoderConfig;
  usesDescription: boolean;
  timestampUs: number;
  frameIntervalUs: number;
  width: number;
  height: number;
  needsKeyframe: boolean;
}

interface HevcCandidate {
  codec: string;
  description?: Uint8Array;
  software: boolean;
}

const STALL_TIMEOUT_MS = 2500;
/** The page is behind once this many frames given to the decoder are still not painted, the oldest of them for over
 *  BEHIND_MS: it then skips picture frames up to the next keyframe, which it shows at once (stale frames dropped). The
 *  box only sees what reached the page (LagGate), not a decoder slower than the stream: a Zeekr 7X (Chrome 124,
 *  2026-10-19, 60 fps asked, ~17-20 ms a frame) had 504 to 1689 frames queued, seconds behind and never catching up.
 *  A still screen leaves one or two frames held in the decoder, a burst after a hiccup is young: neither counts. */
const BEHIND_FRAMES = 8;
const BEHIND_MS = 200;
/** While skipping, the phone is asked for a keyframe at most this often (the box passes every ask on). */
const KEYFRAME_ASK_MS = 1000;
// The shortest gap counted as a hole: what the box's own rule for a pause of the iPhone's begins at
// (StreamReceiveStats.PAUSE_NS, half a freeze), so that every gap from here on is known to be the iPhone's or not.
const HOLE_MS = 125;

/** Decodes CarPlay's H.264/H.265 stream with WebCodecs and paints it to a canvas. */
export class VideoPlayer {
  private state: DecoderState | null = null;
  private lastConfig: VideoConfigMessage | null = null;
  private preferHardware = true;
  private generation = 0;
  private watchdog: number | null = null;
  private framesRendered = 0;
  private lastFrameSize = { width: 0, height: 0 };

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly onError: (message: string) => void,
    private readonly onFrame: () => void,
    private readonly onRequestKeyframe: () => void,
    private readonly onResolutionChange: (width: number, height: number) => void = () => {},
    compat = false,
  ) {
    // Compatible display (compat-display.ts): neither the low-latency canvas nor the hardware-decoder preference,
    // which on an older car browser can fail without an error - frames decoded, nothing on the screen.
    this.preferHardware = !compat;
    // Low-latency canvas: frames reach the screen without waiting for the page compositor (about one
    // frame sooner where supported). Created first, so every later getContext('2d') returns this one.
    // alpha:false always: the picture is opaque, and Chrome only honours desynchronized on an opaque canvas with no
    // DOM above it (media_performance_audit #8); whether it took is read back for the viewer log (desynchronized).
    const context = this.canvas.getContext('2d', compat ? { alpha: false } : { alpha: false, desynchronized: true });
    const attributes = (context as (CanvasRenderingContext2D & { getContextAttributes?: () => { desynchronized?: boolean } }) | null)?.getContextAttributes?.();
    this.desynchronized = attributes ? (attributes.desynchronized ? 1 : 0) : -1;
  }

  /** Whether the browser gave the low-latency (desynchronized) canvas: 1, 0, or -1 when it cannot say. */
  readonly desynchronized: number;

  get isConfigured(): boolean {
    return this.state !== null;
  }

  get decodeQueueSize(): number {
    return this.state?.decoder.decodeQueueSize ?? 0;
  }

  /** Timestamp of the most recent frame arrival; used for the latency readout. */
  lastArrivalAt = 0;
  /** Smoothed time from frame arrival to canvas paint (decoder delay), in ms. */
  decodeLatencyMs = 0;
  private readonly arrivals = new Map<number, number>();
  /** For the box's viewer log: gaps in an otherwise flowing stream (network or box), frames the decoder held long,
   *  frames skipped to catch up and the keyframes it caught up at. */
  private stall = VideoPlayer.noStalls();
  private lastGaps = [Infinity, Infinity];
  /** Where each freeze came from (2026-12-15), from the box's send times on the frames (protocol.ts sentUs). A gap the
   *  box already had when it passed the frames on came from the iPhone's side (the iPhone or its Wi-Fi to the box: the
   *  box's own log, "ptsMaxMs" against "readMaxMs", tells which); the rest arose between the box and this page (the
   *  car's Wi-Fi, TCP, or this page busy), as did all of a gap the box made by holding frames back from a page that
   *  was behind (afterHold). A freeze is counted on the side that holds most of it; the largest share of each side is
   *  kept too. linkMaxMs: the most the box-to-page path delayed one frame over the one before it. */
  private split = VideoPlayer.noSplit();
  /** When each freeze of the last minute was counted, for the debug overlay (freezesWithin). */
  private freezeAt: number[] = [];
  /** Gaps that are no freeze of the stream (1.8.2), counted apart for the box's viewer log. "pauses": the iPhone itself
   *  sent nothing new for most of the gap (the box's Wire.FLAG_AFTER_PAUSE on the frame that ended it): a still screen,
   *  or one that changes once a second. "stopped": this page itself was stopped for most of the gap, its own
   *  once-a-second timer did not run (pageTick): the car's browser paused it. The drives of 2026-12-20 had 169 freezes
   *  counted while about four were seen: 163 on the iPhone's side, of which the box found nearly all to be the iPhone's
   *  own pauses, and three of the six on the car's side were the browser stopping this page for 22.7 s, 3 s and 5 min. */
  private skip = VideoPlayer.noSkip();
  private lastAfterPause = false;
  /** When main.ts's once-a-second timer last ran (NaN before it first does) and the spans it did not run in. */
  private lastTick = NaN;
  private stops: Array<[number, number]> = [];
  private lastSentUs = 0;
  private lastBoxGaps = [NaN, NaN];
  private skipping = false;
  private keyframeAskedAt = -Infinity;
  /** Holes (review 2027-01-02): gaps of HOLE_MS to 250 ms with frames flowing before and after, too short to be counted
   *  as a freeze and long enough to be seen as a hitch (five frames at 36 a second), in which frames were made and came
   *  late. A gap the iPhone made itself by having nothing new to show is none: the box marks the frame that ends one
   *  (afterPause), for gaps of over 125 ms at the box, which is why holes begin there. On 2026-12-28 there was a hole
   *  every 10.5 s, 203 in 41 minutes, frames made in time that reached the box 0.14 to 0.19 s late, and only the box's
   *  five-second maxima showed them. "holesLink": those of which the way from the box to this page holds more than
   *  half (the others are on the iPhone's side of the box). */
  private hole = VideoPlayer.noHoles();
  private static noHoles() { return { holes: 0, holeMaxMs: 0, holesLink: 0 }; }
  private static noStalls() { return { stalls: 0, stallMaxMs: 0, slowFrames: 0, paintMaxMs: 0, skipped: 0, caughtUp: 0 }; }
  private static noSplit() { return { stallsPhone: 0, stallsLink: 0, stallPhoneMs: 0, stallLinkMs: 0, linkMaxMs: -1 }; }
  private static noSkip() { return { pauses: 0, pauseMaxMs: 0, stopped: 0, stoppedMaxMs: 0 }; }
  /** From main.ts's once-a-second timer: it ran at `now`, after not running for `stoppedMs` (0 when on time). */
  pageTick(now: number, stoppedMs = 0): void {
    if (stoppedMs > 0) { this.stops.push([now - stoppedMs, now]); if (this.stops.length > 8) this.stops.shift(); }
    this.lastTick = now;
  }
  /** Whether this page itself was stopped for most of the gap from `from` to `to`: a hidden page, the timer's own
   *  record of a span it did not run in, or a timer that has not run since before the middle of the gap (the frames
   *  after a pause can come before the timer catches up). Without the timer (no pageTick yet) nothing is said. */
  private stoppedDuring(from: number, to: number, now: number): boolean {
    if (typeof document !== 'undefined' && document.hidden) return true;
    const half = (to - from) / 2;
    if (now - this.lastTick > 2500 && to - this.lastTick > half) return true;
    return this.stops.some(([start, end]) => Math.min(end, to) - Math.max(start, from) > half);
  }
  /** The report's counts; the freezes' sides only when a freeze had them, linkMaxMs only from a box that times frames. */
  /** How many freezes (as the report counts them) the last `ms` had. */
  freezesWithin(ms: number, now = performance.now()): number {
    while (this.freezeAt.length && now - this.freezeAt[0] > ms) this.freezeAt.shift();
    return this.freezeAt.length;
  }
  takeStalls() {
    const stall = this.stall, split = this.split, skip = this.skip, hole = this.hole;
    this.stall = VideoPlayer.noStalls(); this.split = VideoPlayer.noSplit(); this.skip = VideoPlayer.noSkip(); this.hole = VideoPlayer.noHoles();
    const { linkMaxMs, ...sides } = split;
    return { ...stall, ...(sides.stallsPhone || sides.stallsLink ? sides : {}), ...(linkMaxMs >= 0 ? { linkMaxMs } : {}),
      ...(skip.pauses || skip.stopped ? skip : {}), ...(hole.holes ? hole : {}) };
  }

  configure(message: VideoConfigMessage): void {
    void this.configureAsync(message);
  }

  private async configureAsync(message: VideoConfigMessage): Promise<void> {
    // The phone repeats its codec config with every keyframe the box asks for (after frames were dropped to
    // stay current): the running decoder takes that keyframe as it is, and a new one only blanks the picture.
    if (this.state?.decoder.state === 'configured' && sameConfig(this.lastConfig, message)) return;
    this.close();
    const generation = this.generation;
    this.lastConfig = message;
    if (typeof VideoDecoder === 'undefined') {
      this.onError(
        'VideoDecoder is not available (WebCodecs needs a secure context).',
      );
      return;
    }
    try {
      if (message.codec === VideoCodec.H264) {
        this.configureH264(message, generation);
        return;
      }
      await this.configureH265(message, generation);
    } catch (error) {
      if (generation === this.generation) {
        this.fail(`Video decoder rejected the stream: ${describeError(error)}`);
      }
    }
  }

  private configureH264(message: VideoConfigMessage, generation: number): void {
    const descriptionPresent = message.codecData.length > 4;
    const config: VideoDecoderConfig = {
      codec: avcCodecString(message.codecData),
      codedWidth: message.width,
      codedHeight: message.height,
      hardwareAcceleration: this.preferHardware ? 'prefer-hardware' : 'no-preference',
      optimizeForLatency: true,
      ...(descriptionPresent ? { description: message.codecData } : {}),
    };
    const decoder = this.createDecoder(generation);
    try {
      decoder.configure(config);
    } catch (error) {
      decoder.close();
      throw error;
    }
    if (generation !== this.generation) {
      decoder.close();
      return;
    }
    this.adopt(decoder, config, descriptionPresent, message);
  }

  private async configureH265(message: VideoConfigMessage, generation: number): Promise<void> {
    const candidates = hevcCodecCandidates(message.codecData);
    for (const candidate of candidates) {
      if (generation !== this.generation) return;
      const config: VideoDecoderConfig = {
        codec: candidate.codec,
        codedWidth: message.width,
        codedHeight: message.height,
        hardwareAcceleration: candidate.software || !this.preferHardware ? 'no-preference' : 'prefer-hardware',
        optimizeForLatency: true,
        ...(candidate.description ? { description: candidate.description } : {}),
      };
      const support = await VideoDecoder.isConfigSupported(config).catch(() => null);
      if (generation !== this.generation) return;
      if (!support?.supported) continue;
      const decoder = this.createDecoder(generation);
      try {
        decoder.configure(config);
      } catch (error) {
        decoder.close();
        continue;
      }
      this.adopt(decoder, config, candidate.description !== undefined, message);
      // The keyframe sent immediately after the config may have arrived while the support probe was pending.
      this.requestKeyframe();
      return;
    }
    this.onError(
      'H.265/HEVC stream: no decoder configuration of this browser accepted it.',
    );
    this.onRequestKeyframe();
  }

  private adopt(decoder: VideoDecoder, config: VideoDecoderConfig, usesDescription: boolean, message: VideoConfigMessage): void {
    this.skipping = false;
    this.state = {
      decoder,
      config,
      usesDescription,
      timestampUs: 0,
      frameIntervalUs: Math.round(1_000_000 / 60),
      width: message.width,
      height: message.height,
      needsKeyframe: true,
    };
    this.resizeCanvas(message.width, message.height);
    this.onResolutionChange(message.width, message.height);
    this.framesRendered = 0;
    this.armWatchdog();
    this.onError('');
  }

  pushFrame(message: VideoFrameMessage): void {
    const state = this.state;
    if (!state) return;
    const now = performance.now(), gap = this.lastArrivalAt ? now - this.lastArrivalAt : Infinity;
    // A still screen brings about one frame a second, and motion that ends leaves such a gap too: only a gap with
    // frames flowing before and after it is a hiccup.
    const sent = message.sentUs ?? 0;
    const boxGap = !sent || !this.lastSentUs || sent < this.lastSentUs ? NaN : message.afterHold ? 0 : (sent - this.lastSentUs) / 1000;
    const [before, held] = this.lastGaps, heldAtBox = this.lastBoxGaps[1];
    if (before < 60 && held > 250 && gap < 60) {
      const link = Number.isNaN(heldAtBox) ? NaN : Math.max(0, held - heldAtBox), skip = this.skip;
      if (this.stoppedDuring(this.lastArrivalAt - held, this.lastArrivalAt, now)) {
        skip.stopped++; skip.stoppedMaxMs = Math.max(skip.stoppedMaxMs, Math.round(held));
      } else if (this.lastAfterPause && !(link > held / 2)) {
        skip.pauses++; skip.pauseMaxMs = Math.max(skip.pauseMaxMs, Math.round(held));
      } else {
        this.stall.stalls++; this.stall.stallMaxMs = Math.max(this.stall.stallMaxMs, Math.round(held));
        this.freezeAt.push(now); if (this.freezeAt.length > 120) this.freezeAt.shift();
        if (!Number.isNaN(link)) {
          const split = this.split;
          if (link > held / 2) split.stallsLink++; else split.stallsPhone++;
          split.stallPhoneMs = Math.max(split.stallPhoneMs, Math.round(Math.min(held, heldAtBox)));
          split.stallLinkMs = Math.max(split.stallLinkMs, Math.round(link));
        }
      }
    } else if (before < 60 && held > HOLE_MS && gap < 60 && !this.stoppedDuring(this.lastArrivalAt - held, this.lastArrivalAt, now)) {
      // The iPhone's own pause is none, as for a freeze above. (The box marks one when its own gap was over 125 ms, so
      // in a gap this short the way to the page cannot hold the greater part as well.)
      if (!this.lastAfterPause) {
        const hole = this.hole;
        hole.holes++; hole.holeMaxMs = Math.max(hole.holeMaxMs, Math.round(held));
        if (!Number.isNaN(heldAtBox) && held - heldAtBox > held / 2) hole.holesLink++;
      }
    }
    this.lastAfterPause = message.afterPause === true;
    // How much the way from the box delayed this frame. A gap in which this page itself was stopped is not the way's
    // (review 2027-01-02): the record of 2026-12-28 had linkMaxMs of 71 s and 179 s, and both were the browser
    // stopping the page, which "stopped" and the page's own events say already.
    if (!Number.isNaN(boxGap) && Number.isFinite(gap) && !(gap > 250 && this.stoppedDuring(this.lastArrivalAt, now, now)))
      this.split.linkMaxMs = Math.max(this.split.linkMaxMs, Math.round(Math.max(0, gap - boxGap)));
    this.lastGaps = [held, gap];
    this.lastBoxGaps = [heldAtBox, boxGap];
    if (sent) this.lastSentUs = sent;
    this.lastArrivalAt = now;
    if (message.data.length === 0) return;
    const oldest = this.arrivals.size >= BEHIND_FRAMES ? this.arrivals.values().next().value : undefined;
    const behind = oldest !== undefined && now - oldest > BEHIND_MS;
    if (message.keyframe) {
      if (this.skipping || behind) this.catchUp(state);
    } else if (state.needsKeyframe || this.skipping || behind) {
      this.skipping = true;
      this.stall.skipped++;
      // Not asked while the page is hidden (the car shows something else): the next frame once shown asks.
      this.requestKeyframe();
      return;
    }
    // Do not scan/copy payloads that the backlog gate will discard.
    const data = state.usesDescription ? annexBToAvcc(message.data) : message.data;
    state.needsKeyframe = false;
    state.timestampUs += state.frameIntervalUs;
    this.arrivals.set(state.timestampUs, this.lastArrivalAt);
    if (this.arrivals.size > 120) this.arrivals.delete(this.arrivals.keys().next().value!);
    try {
      state.decoder.decode(
        new EncodedVideoChunk({
          type: message.keyframe ? 'key' : 'delta',
          timestamp: state.timestampUs,
          data,
        }),
      );
    } catch (error) {
      this.fail(`Video decode failed: ${describeError(error)}`);
    }
  }

  private requestKeyframe(): void {
    const now = performance.now();
    if (now - this.keyframeAskedAt >= KEYFRAME_ASK_MS && !document.hidden) {
      this.keyframeAskedAt = now;
      this.onRequestKeyframe();
    }
  }

  /** Drops what the decoder still holds (all older than this keyframe), so the keyframe is painted next. */
  private catchUp(state: DecoderState): void {
    this.skipping = false;
    this.stall.caughtUp++;
    this.arrivals.clear();
    try {
      state.decoder.reset();
      state.decoder.configure(state.config);
    } catch {
      // A decoder that cannot reset decodes the keyframe after what it holds.
    }
  }

  close(): void {
    // Also invalidate a pending isConfigSupported() promise, even before a decoder has been adopted.
    this.generation++;
    const state = this.state;
    this.state = null;
    this.arrivals.clear();
    this.keyframeAskedAt = -Infinity;
    this.lastArrivalAt = 0;
    this.lastGaps = [Infinity, Infinity];
    this.lastSentUs = 0;
    this.lastBoxGaps = [NaN, NaN];
    this.decodeLatencyMs = 0;
    this.clearWatchdog();
    if (state) {
      try {
        state.decoder.close();
      } catch {
        // Already closed.
      }
    }
  }

  /**
   * Tears the decoder down and recovers: silently retries in software when the hardware decoder
   * failed, and asks the phone for a fresh keyframe (which also re-sends the codec config).
   */
  private fail(message: string): void {
    this.close();
    if (this.preferHardware) {
      this.preferHardware = false;
      if (this.lastConfig) {
        this.configure(this.lastConfig);
        return;
      }
    }
    this.onError(message);
    this.onRequestKeyframe();
  }

  private createDecoder(generation: number): VideoDecoder {
    return new VideoDecoder({
      output: (frame) => {
        try {
          if (generation === this.generation) this.paint(frame);
        } finally {
          frame.close();
        }
      },
      error: (error) => { if (generation === this.generation) this.fail(`Video decoder error: ${error.message}`); },
    });
  }

  private armWatchdog(): void {
    this.clearWatchdog();
    this.watchdog = window.setTimeout(() => {
      this.watchdog = null;
      if (this.state && this.framesRendered === 0) {
        this.onRequestKeyframe();
        this.armWatchdog();
      }
    }, STALL_TIMEOUT_MS);
  }

  private clearWatchdog(): void {
    if (this.watchdog !== null) {
      window.clearTimeout(this.watchdog);
      this.watchdog = null;
    }
  }

  private paint(frame: VideoFrame): void {
    this.framesRendered += 1;
    this.clearWatchdog();
    const context = this.canvas.getContext('2d');
    if (!context) return;
    if (frame.displayWidth !== this.lastFrameSize.width || frame.displayHeight !== this.lastFrameSize.height) {
      this.lastFrameSize = { width: frame.displayWidth, height: frame.displayHeight };
      this.resizeCanvas(frame.displayWidth, frame.displayHeight);
      this.onResolutionChange(frame.displayWidth, frame.displayHeight);
    }
    context.drawImage(frame, 0, 0, this.canvas.width, this.canvas.height);
    const arrived = this.arrivals.get(frame.timestamp);
    // Frames come out in order: any older still listed were never painted (the decoder let them go).
    for (const timestamp of this.arrivals.keys()) {
      if (timestamp > frame.timestamp) break;
      this.arrivals.delete(timestamp);
    }
    if (arrived !== undefined) {
      const latency = performance.now() - arrived;
      this.decodeLatencyMs = this.decodeLatencyMs ? this.decodeLatencyMs * 0.9 + latency * 0.1 : latency;
      if (latency > 150) this.stall.slowFrames++;
      this.stall.paintMaxMs = Math.max(this.stall.paintMaxMs, Math.round(latency));
    }
    this.onFrame();
  }

  private resizeCanvas(width: number, height: number): void {
    // Setting a canvas size, even the same one, clears it: keep the last picture up until the next one.
    if (width > 0 && height > 0 && (this.canvas.width !== width || this.canvas.height !== height)) {
      this.canvas.width = width;
      this.canvas.height = height;
    }
  }
}

function sameConfig(a: VideoConfigMessage | null, b: VideoConfigMessage): boolean {
  return a !== null && a.codec === b.codec && a.width === b.width && a.height === b.height &&
    a.codecData.length === b.codecData.length && a.codecData.every((value, i) => value === b.codecData[i]);
}

/**
 * Builds HEVC codec strings from an hvcC record, most specific first.
 *
 * WebCodecs accepts `hvc1` with an hvcC description; the profile-compatibility flags in the codec
 * string are bit-reversed relative to the record (ISO/IEC 14496-15).
 */
function hevcCodecCandidates(hvcC: Uint8Array): HevcCandidate[] {
  const candidates: HevcCandidate[] = [];
  if (hvcC.length >= 13) {
    const view = new DataView(hvcC.buffer, hvcC.byteOffset, hvcC.byteLength);
    const profileSpace = ['', 'A', 'B', 'C'][(hvcC[1] >> 6) & 0x03] ?? '';
    const tier = (hvcC[1] & 0x20) !== 0 ? 'H' : 'L';
    const profileIdc = hvcC[1] & 0x1f;
    const compat = reverseBits32(view.getUint32(2)) >>> 0;
    const levelIdc = hvcC[12];
    const constraints: number[] = [];
    for (let index = 6; index <= 11; index += 1) constraints.push(hvcC[index]);
    while (constraints.length > 0 && constraints[constraints.length - 1] === 0) constraints.pop();
    const constraintHex = constraints
      .map((value) => value.toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase();
    const base = `hvc1.${profileSpace}${profileIdc}.${compat.toString(16)}.${tier}${levelIdc}`;
    if (constraintHex) candidates.push({ codec: `${base}.${constraintHex}`, description: hvcC, software: false });
    candidates.push({ codec: base, description: hvcC, software: false });
    candidates.push({ codec: base, description: hvcC, software: true });
  }
  candidates.push({ codec: 'hvc1.1.6.L120.B0', description: hvcC, software: true });
  return candidates;
}

function reverseBits32(value: number): number {
  let result = 0;
  for (let index = 0; index < 32; index += 1) {
    result = ((result << 1) | (value & 1)) >>> 0;
    value >>>= 1;
  }
  return result >>> 0;
}

function describeError(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}
