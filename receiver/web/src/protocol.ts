import type { Fix } from './location';
import type { BoxNote } from './waiting';
/** Binary wire framing shared with the server (`Wire.kt`). */

export const WireType = {
  VideoConfig: 1,
  VideoFrame: 2,
  AudioConfig: 3,
  AudioPacket: 4,
  ScreenActive: 5,
  AudioStopped: 6,
} as const;

export const VideoCodec = { H264: 1, H265: 2 } as const;
export const AudioCodec = { AacLc: 1, Opus: 2, Lpcm: 3 } as const;

export interface VideoConfigMessage {
  kind: 'video-config';
  streamType: number;
  codec: number;
  width: number;
  height: number;
  codecData: Uint8Array;
}

export interface VideoFrameMessage {
  kind: 'video-frame';
  streamType: number;
  keyframe: boolean;
  data: Uint8Array;
  /** When the box passed the frame on, in µs of its own clock (2026-12-15; 0 from an older box): only differences
   *  between frames mean anything (video.ts, where a freeze came from). */
  sentUs?: number;
  /** The box held picture frames back from this page just before this one (2026-12-15, Wire.FLAG_AFTER_HOLD). */
  afterHold?: boolean;
  /** The iPhone itself sent nothing new for most of the gap before this frame (1.8.2, Wire.FLAG_AFTER_PAUSE): a still
   *  screen, or one that changes once a second. Not a freeze (video.ts). */
  afterPause?: boolean;
}

export interface AudioConfigMessage {
  kind: 'audio-config';
  streamType: number;
  codec: number;
  sampleRate: number;
  channels: number;
  name: string;
  description: Uint8Array;
}

export interface AudioPacketMessage {
  kind: 'audio-packet';
  streamType: number;
  timestampUs: number;
  data: Uint8Array;
}

export interface ScreenActiveMessage {
  kind: 'screen-active';
  streamType: number;
  active: boolean;
}

export interface AudioStoppedMessage {
  kind: 'audio-stopped';
  streamType: number;
}

export type WireMessage =
  | VideoConfigMessage
  | VideoFrameMessage
  | AudioConfigMessage
  | AudioPacketMessage
  | ScreenActiveMessage
  | AudioStoppedMessage;

export interface TouchContact {
  id: number;
  x: number;
  y: number;
  down: boolean;
}

export interface KnobState {
  select: boolean;
  home: boolean;
  back: boolean;
  x: number;
  y: number;
  wheel: number;
}

export type ClientMessage =
  | { type: 'touch'; contacts: TouchContact[] }
  | { type: 'media'; media: number }
  | { type: 'knob'; knob: KnobState }
  | { type: 'siri' }
  | { type: 'night'; night: boolean }
  | { type: 'telephony'; telephony: number }
  | { type: 'keyframe' }
  | { type: 'stats'; stats: Record<string, number> }
  | { type: 'ping' }
  | { type: 'ack'; mark: number }
  | { type: 'location'; location: Fix }
  /** Somebody looks at this page and there is no CarPlay on it; tapped: they asked for it (CallRound.kt). */
  | { type: 'invite'; tapped?: true };

export interface ServerMessage {
  /** "mark": answered at once with an "ack", so the box knows how far behind this page is (LagGate). */
  mark?: number;
  type: string;
  deviceName?: string;
  sessionActive?: boolean;
  /** With sessionActive false: ended to apply a new display, the iPhone comes straight back. */
  restarting?: boolean;
  /** "duck": the music's gain the iPhone asks for (1 = as sent) and the ramp to it in ms (duckAudio/unduckAudio). */
  level?: number;
  ms?: number;
  width?: number;
  height?: number;
  viewers?: number;
  message?: string;
  /** "box", "hello" and "bye": what the box knows about the wait, and about itself (waiting.ts). */
  box?: BoxNote;
}

/** Parses a binary WebSocket payload. Byte payloads are read-only views of the received buffer (no frame copy). */
export function parseWireMessage(buffer: ArrayBuffer): WireMessage | null {
  if (buffer.byteLength < 2) return null;
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  const type = bytes[0];
  switch (type) {
    case WireType.VideoConfig: {
      if (buffer.byteLength < 11) return null;
      return {
        kind: 'video-config',
        streamType: bytes[1],
        codec: bytes[2],
        width: view.getUint32(3, true),
        height: view.getUint32(7, true),
        codecData: bytes.subarray(11),
      };
    }
    case WireType.VideoFrame: {
      if (buffer.byteLength < 11) return null;
      return {
        kind: 'video-frame',
        streamType: bytes[1],
        keyframe: (bytes[2] & 1) === 1,
        data: bytes.subarray(11),
        sentUs: view.getUint32(3, true) + view.getUint32(7, true) * 2 ** 32,
        afterHold: (bytes[2] & 2) === 2,
        afterPause: (bytes[2] & 4) === 4,
      };
    }
    case WireType.AudioConfig: {
      if (buffer.byteLength < 9) return null;
      const nameLength = bytes[8];
      const descriptionStart = 9 + nameLength;
      if (descriptionStart > bytes.length) return null;
      return {
        kind: 'audio-config',
        streamType: bytes[1],
        codec: bytes[2],
        sampleRate: view.getUint32(3, true),
        channels: bytes[7],
        name: new TextDecoder().decode(bytes.subarray(9, descriptionStart)),
        description: bytes.subarray(descriptionStart),
      };
    }
    case WireType.AudioPacket: {
      if (buffer.byteLength < 10) return null;
      return {
        kind: 'audio-packet',
        streamType: bytes[1],
        timestampUs: Number(view.getBigUint64(2, true)),
        data: bytes.subarray(10),
      };
    }
    case WireType.ScreenActive:
      if (bytes.length < 3) return null;
      return { kind: 'screen-active', streamType: bytes[1], active: bytes[2] === 1 };
    case WireType.AudioStopped:
      return { kind: 'audio-stopped', streamType: bytes[1] };
    default:
      return null;
  }
}

/** Converts an Annex B NAL stream to 4-byte-length-prefixed AVCC units. */
export function annexBToAvcc(data: Uint8Array): Uint8Array {
  const units: Array<{ offset: number; length: number }> = [];
  let index = 0;
  while (index + 3 < data.length) {
    let startLength = 0;
    if (data[index] === 0 && data[index + 1] === 0 && data[index + 2] === 1) {
      startLength = 3;
    } else if (
      index + 4 <= data.length &&
      data[index] === 0 &&
      data[index + 1] === 0 &&
      data[index + 2] === 0 &&
      data[index + 3] === 1
    ) {
      startLength = 4;
    }
    if (startLength === 0) {
      index += 1;
      continue;
    }
    const nalStart = index + startLength;
    let nextStart = -1;
    let scan = nalStart;
    while (scan + 2 < data.length) {
      if (data[scan] === 0 && data[scan + 1] === 0) {
        if (data[scan + 2] === 1) {
          nextStart = scan;
          break;
        }
        if (scan + 3 < data.length && data[scan + 2] === 0 && data[scan + 3] === 1) {
          nextStart = scan;
          break;
        }
      }
      scan += 1;
    }
    const nalEnd = nextStart === -1 ? data.length : nextStart;
    if (nalEnd > nalStart) units.push({ offset: nalStart, length: nalEnd - nalStart });
    index = nalEnd;
  }
  if (units.length === 0) return data;
  let total = 0;
  for (const unit of units) total += 4 + unit.length;
  const output = new Uint8Array(total);
  const view = new DataView(output.buffer);
  let offset = 0;
  for (const unit of units) {
    view.setUint32(offset, unit.length);
    output.set(data.subarray(unit.offset, unit.offset + unit.length), offset + 4);
    offset += 4 + unit.length;
  }
  return output;
}

/** Builds the WebCodecs codec string from an AVCDecoderConfigurationRecord. */
export function avcCodecString(avcC: Uint8Array): string {
  if (avcC.length < 4) return 'avc1.42E01E';
  const hex = (value: number) => value.toString(16).padStart(2, '0');
  return `avc1.${hex(avcC[1])}${hex(avcC[2])}${hex(avcC[3])}`;
}
