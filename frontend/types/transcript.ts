/** Mirrors backend `SpeakerRead`. */
export interface Speaker {
  id: string;
  /** Stable diarization label, e.g. SPEAKER_00. */
  speaker_identifier: string;
  display_name: string;
}

/** Mirrors backend `WordRead`. Times are seconds; null when the aligner couldn't place the word. */
export interface TranscriptWord {
  word: string;
  start_time: number | null;
  end_time: number | null;
  confidence: number | null;
}

/** Mirrors backend `SegmentRead`. */
export interface TranscriptSegment {
  id: string;
  segment_index: number;
  start_time: number;
  end_time: number;
  text: string;
  confidence: number | null;
  speaker_id: string | null;
  words: TranscriptWord[];
}

/** Mirrors backend `TranscriptRead`. */
export interface Transcript {
  meeting_id: string;
  language: string | null;
  duration: number | null;
  speakers: Speaker[];
  segments: TranscriptSegment[];
}

/** Mirrors backend `AudioUrlRead`: a short-lived URL `<audio>` can play without headers. */
export interface AudioUrl {
  url: string;
  expires_at: string;
}
