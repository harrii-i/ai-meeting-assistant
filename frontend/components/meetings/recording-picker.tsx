"use client";

import { FileAudio, Upload, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { MAX_UPLOAD_MB, RECORDING_EXTENSIONS } from "@/lib/constants";
import { formatFileSize } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACCEPT = [...RECORDING_EXTENSIONS, "audio/*", "video/*"].join(",");
const FORMATS = RECORDING_EXTENSIONS.map((e) => e.slice(1).toUpperCase()).join(", ");

/** Drag-and-drop or browse for one recording. Validation is the caller's job (`onSelect`). */
export function RecordingPicker({
  file,
  onSelect,
  onClear,
  disabled = false,
  ...control
}: {
  file: File | null;
  onSelect: (file: File) => void;
  onClear: () => void;
  disabled?: boolean;
  id?: string;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (dropped && !disabled) onSelect(dropped);
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      data-dragging={dragging || undefined}
      className={cn(
        "rounded-xl border border-dashed p-4 transition-colors sm:p-6",
        dragging && "border-primary bg-primary/5",
        control["aria-invalid"] && "border-destructive",
      )}
    >
      <input
        ref={input}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        disabled={disabled}
        onChange={(event) => {
          const picked = event.target.files?.[0];
          if (picked) onSelect(picked);
          event.target.value = ""; // picking the same file again still fires onChange
        }}
        {...control}
      />
      {file ? (
        <div className="flex items-center gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <FileAudio className="size-5" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" title={file.name}>
              {file.name}
            </p>
            <p className="text-xs text-muted-foreground">{formatFileSize(file.size)}</p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={onClear}
            disabled={disabled}
            aria-label={`Remove ${file.name}`}
          >
            <X aria-hidden />
          </Button>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-3 py-4 text-center">
          <span className="flex size-11 items-center justify-center rounded-full bg-muted text-muted-foreground">
            <Upload className="size-5" aria-hidden />
          </span>
          <div className="space-y-1">
            <p className="text-sm font-medium">Drag and drop a recording here</p>
            <p className="text-xs text-muted-foreground">
              {FORMATS} · up to {MAX_UPLOAD_MB} MB
            </p>
          </div>
          <Button type="button" variant="outline" size="sm" onClick={() => input.current?.click()} disabled={disabled}>
            Choose file
          </Button>
        </div>
      )}
    </div>
  );
}
