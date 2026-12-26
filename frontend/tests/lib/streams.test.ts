import { describe, expect, it } from "vitest";

import { readServerSentEvents } from "@/lib/sse";
import { ApiError } from "@/services/api-client";
import * as processingService from "@/services/processing-service";

import { fail, mockApi, ok, signIn, sse, testUser } from "../utils";

function streamOf(...chunks: string[]) {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)));
      controller.close();
    },
  });
}

async function collect<T>(events: AsyncIterable<T>): Promise<T[]> {
  const all: T[] = [];
  for await (const event of events) all.push(event);
  return all;
}

describe("server-sent events", () => {
  it("parses events split across chunks and skips comments", async () => {
    const body = streamOf('event: status\ndata: {"a"', ":1}\n\n: keep-alive\n\nevent: deleted\r\ndata: x\r\ndata: y\r\n\r\n", "data: tail");
    expect(await collect(readServerSentEvents(body))).toEqual([
      { event: "status", data: '{"a":1}' },
      { event: "deleted", data: "x\ny" },
    ]);
  });

  it("streams status with the access token, and refreshes it once when expired", async () => {
    signIn("stale");
    const status = { meeting_id: "m1", status: "transcribing", processing_error: null, duration: 12, job: null };
    const calls = mockApi(({ url, headers }) => {
      if (url.pathname.endsWith("/auth/refresh")) {
        return { body: ok({ access_token: "fresh", token_type: "bearer", expires_in: 900, user: testUser }) };
      }
      if (headers.Authorization === "Bearer stale") return { status: 401, body: fail("ACCESS_TOKEN_EXPIRED") };
      return sse([{ event: "status", data: status }, { event: "deleted", data: {} }], { end: true });
    });
    expect(await collect(processingService.streamProcessingStatus("m1"))).toEqual([
      { type: "status", status },
      { type: "deleted" },
    ]);
    const streams = calls.filter((c) => c.url.pathname === "/api/v1/meetings/m1/events");
    expect(streams.map((c) => c.headers.Authorization)).toEqual(["Bearer stale", "Bearer fresh"]);
    expect(streams[1].headers.Accept).toBe("text/event-stream");
  });

  it("turns error responses into ApiErrors", async () => {
    signIn();
    mockApi(() => ({ status: 404, body: fail("MEETING_NOT_FOUND") }));
    const error = await collect(processingService.streamProcessingStatus("m1")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("MEETING_NOT_FOUND");
  });
});
