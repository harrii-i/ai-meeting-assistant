"use client";

import { MicOff, ScrollText } from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { EmptyState, ErrorState } from "@/components/shared/states";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAudioUrl, useTranscript } from "@/hooks/use-processing";
import { languageLabel } from "@/lib/constants";
import { formatDuration, formatTimestamp } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Meeting } from "@/types/meeting";
import type { Speaker, TranscriptSegment } from "@/types/transcript";

/** Distinct, theme-friendly colours for up to eight speakers (then they repeat). */
const SPEAKER_COLOURS = [
  "text-sky-700 dark:text-sky-300",
  "text-violet-700 dark:text-violet-300",
  "text-emerald-700 dark:text-emerald-300",
  "text-amber-700 dark:text-amber-300",
  "text-rose-700 dark:text-rose-300",
  "text-teal-700 dark:text-teal-300",
  "text-fuchsia-700 dark:text-fuchsia-300",
  "text-lime-700 dark:text-lime-300",
];

function TranscriptSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading transcript">
      <Skeleton className="h-10" />
      {Array.from({ length: 5 }, (_, i) => (
        <div key={i} className="space-y-2">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-4 w-full" />
        </div>
      ))}
    </div>
  );
}

/** The meeting's read-only transcript, with the processed audio. Timestamps seek the audio. */
export function TranscriptView({ meeting }: { meeting: Meeting }) {
  const transcript = useTranscript(meeting.id);
  const audio = useAudioUrl(meeting.id);
  const player = useRef<HTMLAudioElement>(null);
  const resumeAt = useRef<number | null>(null);
  const [position, setPosition] = useState(0);

  const speakers = useMemo(() => {
    const byId = new Map<string, { speaker: Speaker; colour: string }>();
    transcript.data?.speakers.forEach((speaker, i) =>
      byId.set(speaker.id, { speaker, colour: SPEAKER_COLOURS[i % SPEAKER_COLOURS.length] }),
    );
    return byId;
  }, [transcript.data]);

  if (transcript.isPending) return <TranscriptSkeleton />;
  if (transcript.error) return <ErrorState error={transcript.error} onRetry={() => void transcript.refetch()} />;

  const { segments, language, duration } = transcript.data;
  if (segments.length === 0) {
    return (
      <EmptyState
        icon={MicOff}
        title="No speech found"
        description="The recording was processed, but no speech was recognised in it."
      />
    );
  }

  function seek(seconds: number) {
    const element = player.current;
    if (!element) return;
    element.currentTime = seconds;
    void element.play().catch(() => undefined); // autoplay may be blocked; the position still moves
  }

  /** The audio URL's token expires after an hour: fetch a fresh one and resume where playback was. */
  function renewAudio() {
    if (resumeAt.current !== null) return; // already renewing
    resumeAt.current = player.current?.currentTime ?? 0;
    void audio.refetch();
  }

  const current = segments.findLast((s) => s.start_time <= position);

  return (
    <div className="space-y-4">
      <Card size="sm" className="sticky top-2 z-10">
        <CardContent className="space-y-2">
          {audio.data ? (
            <audio
              ref={player}
              src={audio.data.url}
              controls
              preload="metadata"
              className="w-full"
              aria-label="Meeting audio"
              onTimeUpdate={(e) => setPosition(e.currentTarget.currentTime)}
              onLoadedMetadata={(e) => {
                if (resumeAt.current !== null) {
                  e.currentTarget.currentTime = resumeAt.current;
                  resumeAt.current = null;
                }
              }}
              onError={renewAudio}
            />
          ) : audio.error ? (
            <p className="text-sm text-muted-foreground">The audio can’t be played right now.</p>
          ) : (
            <Skeleton className="h-10" />
          )}
          <p className="flex flex-wrap gap-x-4 text-xs text-muted-foreground">
            <span className="flex items-center gap-1">
              <ScrollText className="size-3.5" aria-hidden /> {segments.length} segments
            </span>
            {duration != null && <span>{formatDuration(duration)}</span>}
            {language && <span>{languageLabel(language)}</span>}
            {speakers.size > 0 && <span>{speakers.size === 1 ? "1 speaker" : `${speakers.size} speakers`}</span>}
          </p>
        </CardContent>
      </Card>
      <ol className="space-y-1" aria-label="Transcript">
        {segments.map((segment) => (
          <SegmentRow
            key={segment.id}
            segment={segment}
            speaker={segment.speaker_id ? speakers.get(segment.speaker_id) : undefined}
            active={segment === current && position > 0}
            onSeek={seek}
          />
        ))}
      </ol>
    </div>
  );
}

function SegmentRow({
  segment,
  speaker,
  active,
  onSeek,
}: {
  segment: TranscriptSegment;
  speaker?: { speaker: Speaker; colour: string };
  active: boolean;
  onSeek: (seconds: number) => void;
}) {
  return (
    <li
      className={cn("grid grid-cols-[4.5rem_1fr] gap-3 rounded-lg px-2 py-2", active && "bg-primary/5")}
      aria-current={active ? "true" : undefined}
    >
      <button
        type="button"
        onClick={() => onSeek(segment.start_time)}
        className="h-fit rounded pt-0.5 text-left text-xs text-muted-foreground tabular-nums hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        aria-label={`Play from ${formatTimestamp(segment.start_time)}`}
      >
        {formatTimestamp(segment.start_time)}
      </button>
      <div className="min-w-0 space-y-0.5">
        {speaker && <p className={cn("text-xs font-medium", speaker.colour)}>{speaker.speaker.display_name}</p>}
        <p className="text-sm leading-relaxed">{segment.text}</p>
      </div>
    </li>
  );
}
