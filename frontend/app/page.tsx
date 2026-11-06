import { AudioLines } from "lucide-react";

import { SystemStatus } from "@/components/system/system-status";

export default function HomePage() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-10 px-4 py-16">
      <div className="flex max-w-xl flex-col items-center gap-4 text-center">
        <span className="flex size-12 items-center justify-center rounded-xl bg-primary text-primary-foreground">
          <AudioLines className="size-6" aria-hidden />
        </span>
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">MeetScribe</h1>
        <p className="text-balance text-muted-foreground">
          AI meeting assistant — transcripts, speakers, summaries and action items from your recordings.
        </p>
      </div>
      <SystemStatus />
    </main>
  );
}
