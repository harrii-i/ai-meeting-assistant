import { vi } from "vitest";

export interface XhrCall {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: FormData;
  withCredentials: boolean;
}

/** `"hang"` leaves the request open (e.g. to cancel it); otherwise reply after reporting progress. */
type XhrReply = { status?: number; body?: unknown } | "hang";

/**
 * Replace XMLHttpRequest with a scripted fake: `handler(call)` decides the reply. Each request
 * reports upload progress at 50% and 100% before it completes. Returns the calls made.
 */
export function mockXhr(handler: (call: XhrCall) => XhrReply | undefined) {
  const calls: XhrCall[] = [];

  class FakeXhr {
    status = 0;
    responseText = "";
    withCredentials = false;
    upload: { onprogress: ((event: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } =
      { onprogress: null };
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    onabort: (() => void) | null = null;
    onloadend: (() => void) | null = null;
    private call = { method: "", url: "", headers: {} as Record<string, string> };
    private done = false;

    open(method: string, url: string) {
      this.call.method = method;
      this.call.url = url;
    }

    setRequestHeader(name: string, value: string) {
      this.call.headers[name] = value;
    }

    send(body: FormData) {
      const call: XhrCall = { ...this.call, body, withCredentials: this.withCredentials };
      calls.push(call);
      setTimeout(() => {
        const reply = handler(call);
        if (reply === "hang" || this.done) return;
        if (!reply) throw new Error(`Unhandled upload: ${call.method} ${call.url}`);
        this.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
        this.upload.onprogress?.({ lengthComputable: true, loaded: 100, total: 100 });
        this.status = reply.status ?? 200;
        this.responseText = reply.body === undefined ? "" : JSON.stringify(reply.body);
        this.finish(this.onload);
      });
    }

    abort() {
      this.finish(this.onabort);
    }

    private finish(callback: (() => void) | null) {
      if (this.done) return;
      this.done = true;
      callback?.();
      this.onloadend?.();
    }
  }

  vi.stubGlobal("XMLHttpRequest", FakeXhr);
  return calls;
}

export function audioFile(name = "standup.mp3", size = 2048, type = "audio/mpeg"): File {
  return new File([new Uint8Array(size)], name, { type });
}
