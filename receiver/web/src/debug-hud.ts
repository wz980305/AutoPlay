/** Debug overlay over the picture (2026-10-16, asked for in the car): a few numbers only, refreshed once a second
 *  while the switch in Display is on. It takes no touches (pointer-events: none), so CarPlay under it works as usual.
 *
 *  One fact a line, each with its name, and what needs a look in orange (2026-12-15, after the overlay of another app
 *  the owner showed). Two long lines before, their facts joined by middle dots, which the owner reads as machine-made
 *  (ADR-22 point 7; the panel lost its own in 1.6.0). A line of its own needs nothing to join it to the next, a figure
 *  keeps its place while the others change length, and the reader need not know what is normal. */
export interface HudSample {
  width: number; height: number; fps: number; hevc: boolean | null;
  videoKbps: number; decodeMs: number; queue: number;
  /** Last ping round trip to the box (the pong queues behind every frame not yet sent), -1 before the first. */
  rttMs: number;
  /** How the picture meets the screen (2026-12-15): one stream pixel per device pixel, or scaled to a window of
   *  boxW x boxH device pixels. Absent where the browser does not say. */
  shown?: { exact: boolean; boxW: number; boxH: number };
  /** The width CarPlay was told, in mm (2026-12-15): the window's real width times the content-size setting. */
  widthMm?: number;
  /** Car location (1.4.0), while its switch is on: fixes sent per second, the last speed (km/h, null unknown) and,
   *  since 1.5.0, the datum the box applies ("GCJ-02 auto"). */
  location?: { perSecond: number; kmh: number | null; datum?: string };
}

function rate(kbps: number) { return kbps >= 1000 ? `${(kbps / 1000).toFixed(1)} Mbps` : `${Math.round(kbps)} kbps`; }

export interface HudLine { text: string; warn?: boolean }
/** What makes a figure orange: limits the program already acts on, not new judgements. A decode time over 40 ms is
 *  the page's own "slow decoder" (main.ts judgeDecoder); 8 frames waiting is where it starts to skip to a keyframe
 *  (video.ts BEHIND_FRAMES); a round trip of 150 ms is where the box stops calling a page prompt (LagGate, half of its
 *  300 ms). A picture that is scaled is not the window's own pixels. The frame rate has no limit: a still screen
 *  brings one frame a second. */
export const DECODE_SLOW_MS = 40, QUEUE_BEHIND = 8, ROUND_TRIP_LATE_MS = 150;

export function hudLines(s: HudSample, zh: boolean): HudLine[] {
  const lines: HudLine[] = [];
  if (s.width) {
    lines.push({ text: `${s.width}×${s.height}${s.hevc === null ? '' : s.hevc ? ' H.265' : ' H.264'}` });
    // 「点对点」: the word a monitor's menu uses for one picture pixel per screen pixel.
    if (s.shown) lines.push(s.shown.exact ? { text: zh ? '点对点' : 'Pixel for pixel' }
      : { text: `${zh ? '缩放到' : 'Scaled to'} ${s.shown.boxW}×${s.shown.boxH}`, warn: true });
    if (s.widthMm) lines.push({ text: `${zh ? '屏宽' : 'Width'} ${s.widthMm} mm` });
    lines.push({ text: `${Math.round(s.fps)} fps` }, { text: rate(s.videoKbps) },
      { text: `${zh ? '解码' : 'Decode'} ${Math.round(s.decodeMs)} ms`, warn: s.decodeMs > DECODE_SLOW_MS },
      { text: `${zh ? '队列' : 'Queue'} ${s.queue}`, warn: s.queue >= QUEUE_BEHIND });
  } else lines.push({ text: zh ? '尚无画面' : 'No picture yet' });
  lines.push({ text: `${zh ? '往返' : 'Round trip'} ${s.rttMs >= 0 ? `${Math.round(s.rttMs)} ms` : zh ? '无' : 'none'}`,
    warn: s.rttMs >= ROUND_TRIP_LATE_MS });
  if (s.location) {
    lines.push({ text: `${zh ? '车辆定位' : 'Car location'} ${s.location.perSecond.toFixed(1)}/s` });
    if (s.location.kmh !== null) lines.push({ text: `${Math.round(s.location.kmh)} km/h` });
    if (s.location.datum) lines.push({ text: s.location.datum });
  }
  return lines.map(line => line.warn ? line : { text: line.text });
}
