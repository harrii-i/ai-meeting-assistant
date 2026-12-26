import { describe, expect, it } from "vitest";

import { MAX_UPLOAD_BYTES } from "@/lib/constants";
import { fileExtension, titleFromFileName, validateRecordingFile } from "@/lib/validations/recording";
import { ApiError } from "@/services/api-client";
import { uploadRecording } from "@/services/meeting-service";
import { useAuthStore } from "@/stores/auth-store";

import { fail, meeting, mockApi, ok, signIn, testUser } from "../utils";
import { audioFile, mockXhr } from "../xhr-mock";

const UPLOAD_URL = "http://api.test/api/v1/meetings/22222222-2222-2222-2222-222222222222/upload";
const queued = meeting({ status: "queued", has_recording: true, original_filename: "standup.mp3" });

describe("uploadRecording", () => {
  it("posts the file as multipart with the access token, reports progress and unwraps the meeting", async () => {
    signIn("tok-1");
    const calls = mockXhr(() => ({ status: 202, body: ok(queued) }));
    const progress: number[] = [];
    const file = audioFile();

    await expect(uploadRecording(queued.id, file, { onProgress: (f) => progress.push(f) })).resolves.toEqual(queued);
    expect(calls).toHaveLength(1);
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toBe(UPLOAD_URL);
    expect(calls[0].headers.Authorization).toBe("Bearer tok-1");
    expect(calls[0].withCredentials).toBe(true);
    expect(calls[0].body.get("file")).toBeInstanceOf(File);
    expect((calls[0].body.get("file") as File).name).toBe("standup.mp3");
    expect(progress).toEqual([0.5, 1]);
  });

  it("turns error envelopes into ApiErrors", async () => {
    signIn();
    mockXhr(() => ({ status: 415, body: fail("UNSUPPORTED_RECORDING_FORMAT", "Unsupported file type") }));
    const error = await uploadRecording(queued.id, audioFile()).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 415, code: "UNSUPPORTED_RECORDING_FORMAT" });
  });

  it("refreshes an expired access token once and retries the upload", async () => {
    signIn("old");
    mockApi(() => ({ body: ok({ access_token: "new", token_type: "bearer", expires_in: 900, user: testUser }) }));
    const calls = mockXhr((call) =>
      call.headers.Authorization === "Bearer old"
        ? { status: 401, body: fail("ACCESS_TOKEN_EXPIRED") }
        : { status: 202, body: ok(queued) },
    );
    await expect(uploadRecording(queued.id, audioFile())).resolves.toEqual(queued);
    expect(calls.map((c) => c.headers.Authorization)).toEqual(["Bearer old", "Bearer new"]);
    expect(useAuthStore.getState().accessToken).toBe("new");
  });

  it("rejects with an AbortError when cancelled", async () => {
    signIn();
    mockXhr(() => "hang");
    const controller = new AbortController();
    const pending = uploadRecording(queued.id, audioFile(), { signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });

  it("reports network failures", async () => {
    signIn();
    mockXhr(() => "hang");
    const original = globalThis.XMLHttpRequest;
    class Offline extends original {
      send() {
        setTimeout(() => this.onerror?.(new ProgressEvent("error")));
      }
    }
    globalThis.XMLHttpRequest = Offline;
    await expect(uploadRecording(queued.id, audioFile())).rejects.toMatchObject({ code: "NETWORK_ERROR" });
  });
});

describe("recording file validation (mirrors the backend)", () => {
  it("accepts supported formats in any case", () => {
    expect(validateRecordingFile(audioFile("Board.MP3"))).toBeNull();
    expect(validateRecordingFile(audioFile("call.webm", 10, "video/webm"))).toBeNull();
    expect(fileExtension("a.b.M4A")).toBe(".m4a");
  });

  it("rejects unknown types, empty files and files over the limit", () => {
    expect(validateRecordingFile(audioFile("notes.txt"))).toMatch(/Unsupported file type/);
    expect(validateRecordingFile(audioFile("recording"))).toMatch(/Unsupported file type/);
    expect(validateRecordingFile(audioFile("empty.wav", 0))).toBe("This file is empty.");
    const big = audioFile("long.mp3", 1);
    Object.defineProperty(big, "size", { value: MAX_UPLOAD_BYTES + 1 });
    expect(validateRecordingFile(big)).toMatch(/at most 500 MB/);
  });

  it("derives a title from the file name", () => {
    expect(titleFromFileName("Weekly_sync_2026-12-01.m4a")).toBe("Weekly sync 2026-12-01");
    expect(titleFromFileName("standup")).toBe("standup");
  });
});
