import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { RecentMeetings } from "@/components/dashboard/recent-meetings";
import { StatsOverview } from "@/components/dashboard/stats-overview";
import { MeetingDetailView } from "@/components/meetings/meeting-detail-view";
import { MeetingsView } from "@/components/meetings/meetings-view";
import { NewMeetingButton } from "@/components/meetings/new-meeting-button";
import { queryKeys } from "@/lib/query-keys";

import { navigation } from "../navigation-mock";
import { fail, meeting, mockApi, ok, page, renderWithProviders, signIn, type Call } from "../utils";

const isList = (c: Call) => c.method === "GET" && c.url.pathname === "/api/v1/meetings";

const stats = (overrides: Partial<Record<string, number>> = {}) => ({
  total: 7,
  completed: 3,
  in_progress: 2,
  failed: 1,
  total_duration_seconds: 0,
  ...overrides,
});

describe("dashboard statistics", () => {
  it("shows skeletons, then real totals from a single stats request", async () => {
    signIn();
    const calls = mockApi(() => ({ body: ok(stats()) }));
    renderWithProviders(<StatsOverview />);
    expect(screen.getByLabelText("Loading Total meetings")).toBeInTheDocument();

    const region = await screen.findByRole("region", { name: "Statistics" });
    await waitFor(() => expect(within(region).getByText("7")).toBeInTheDocument());
    expect(within(region).getByText("3")).toBeInTheDocument();
    expect(within(region).getByText("2")).toBeInTheDocument();
    // No recording has a duration yet: shown as unavailable, not as "0s".
    expect(within(region).getByText("Available once recordings are processed")).toBeInTheDocument();
    expect(within(region).queryByText("0s")).not.toBeInTheDocument();

    expect(calls).toHaveLength(1);
    expect(calls[0].method).toBe("GET");
    expect(calls[0].url.pathname).toBe("/api/v1/meetings/stats");
  });

  it("shows the total recorded time once recordings have durations", async () => {
    signIn();
    mockApi(() => ({ body: ok(stats({ total_duration_seconds: 2 * 3600 + 5 * 60 + 9 })) }));
    renderWithProviders(<StatsOverview />);
    const region = await screen.findByRole("region", { name: "Statistics" });
    expect(await within(region).findByText("2h 5m")).toBeInTheDocument();
    expect(within(region).getByText("Across all recordings")).toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    signIn();
    let healthy = false;
    mockApi(() => (healthy ? { body: ok(stats()) } : { status: 500, body: fail("INTERNAL_SERVER_ERROR") }));
    renderWithProviders(<StatsOverview />);
    expect(await screen.findByText("Couldn't load statistics")).toBeInTheDocument();
    healthy = true;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "Statistics" })).toBeInTheDocument();
  });
});

describe("recent meetings", () => {
  it("shows the empty state with an upload action", async () => {
    signIn();
    mockApi(() => ({ body: ok(page([])) }));
    renderWithProviders(<RecentMeetings />);
    expect(await screen.findByText("Upload your first recording to get started.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Upload recording/ })).toHaveAttribute("href", "/upload");
  });

  it("lists the newest meetings with status, date and actions", async () => {
    signIn();
    const calls = mockApi(() => ({
      body: ok(page([meeting({ title: "Planning", status: "completed", duration: 125 })], { total: 9 })),
    }));
    renderWithProviders(<RecentMeetings />);
    const item = await screen.findByRole("listitem");
    expect(within(item).getByRole("link", { name: "Planning" })).toHaveAttribute("href", `/meetings/${meeting().id}`);
    expect(within(item).getByText("Completed")).toBeInTheDocument();
    expect(within(item).getByText("2m 5s")).toBeInTheDocument();
    expect(within(item).getByRole("button", { name: "Actions for Planning" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View all \(9\)/ })).toBeInTheDocument();
    expect(Object.fromEntries(calls[0].url.searchParams)).toMatchObject({ page_size: "5", sort_by: "created_at", sort_order: "desc" });
  });
});

describe("meetings page", () => {
  it("queries the API from the URL state and paginates", async () => {
    signIn();
    navigation.pathname = "/meetings";
    navigation.search = "status=failed&sort=oldest&search=retro&ignored=1";
    const calls = mockApi(() => ({
      body: ok(page([meeting({ title: "Retro" })], { total: 30, page: 1, page_size: 12, pages: 3 })),
    }));
    renderWithProviders(<MeetingsView />);
    expect(await screen.findByText("Retro")).toBeInTheDocument();
    expect(Object.fromEntries(calls.find(isList)!.url.searchParams)).toEqual({
      page: "1",
      page_size: "12",
      search: "retro",
      status: "failed",
      sort_by: "created_at",
      sort_order: "asc",
    });
    expect(screen.getByRole("searchbox", { name: "Search meetings" })).toHaveValue("retro");
    expect(screen.getByText(/30 meetings/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(navigation.router.replace).toHaveBeenCalledWith("/meetings?search=retro&status=failed&sort=oldest&page=2", {
      scroll: false,
    });
  });

  it("debounces search and resets to page 1", async () => {
    signIn();
    navigation.pathname = "/meetings";
    navigation.search = "page=3";
    mockApi(() => ({ body: ok(page([meeting()], { total: 40, pages: 4 })) }));
    renderWithProviders(<MeetingsView />);
    await screen.findByText("Weekly sync");

    await userEvent.type(screen.getByRole("searchbox", { name: "Search meetings" }), "plan");
    expect(navigation.router.replace).not.toHaveBeenCalled(); // not per keystroke
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledTimes(1));
    expect(navigation.router.replace).toHaveBeenCalledWith("/meetings?search=plan", { scroll: false });
  });

  it("distinguishes 'no meetings' from 'no matches'", async () => {
    signIn();
    navigation.pathname = "/meetings";
    mockApi(() => ({ body: ok(page([])) }));
    const { unmount } = renderWithProviders(<MeetingsView />);
    expect(await screen.findByText("No meetings yet")).toBeInTheDocument();
    unmount();

    navigation.search = "search=zzz";
    renderWithProviders(<MeetingsView />);
    expect(await screen.findByText("No meetings match your filters")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(navigation.router.replace).toHaveBeenCalledWith("/meetings", { scroll: false });
  });

  it("shows a connectivity error with retry", async () => {
    signIn();
    navigation.pathname = "/meetings";
    let online = false;
    mockApi(() => (online ? { body: ok(page([meeting()])) } : Promise.reject(new TypeError("offline"))));
    renderWithProviders(<MeetingsView />);
    expect(await screen.findByText("You appear to be offline", {}, { timeout: 5000 })).toBeInTheDocument();
    online = true;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Weekly sync")).toBeInTheDocument();
  });
});

describe("meeting details", () => {
  const detail = meeting({ title: "Board review", description: "Quarterly numbers", requested_language: "de" });

  it("renders metadata, the upload card and disabled future tabs", async () => {
    signIn();
    navigation.params = { meetingId: detail.id };
    mockApi(() => ({ body: ok(detail) }));
    renderWithProviders(<MeetingDetailView />);
    expect(await screen.findByRole("heading", { level: 1, name: "Board review" })).toBeInTheDocument();
    expect(screen.getByText("Quarterly numbers")).toBeInTheDocument();
    expect(screen.getByText("German")).toBeInTheDocument();
    expect(screen.getByText("Upload the recording")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    for (const name of ["Transcript", "Summary", "Action items", "AI chat"]) {
      expect(screen.getByRole("tab", { name })).toHaveAttribute("aria-disabled", "true");
    }
  });

  it.each([
    [404, fail("MEETING_NOT_FOUND", "Meeting not found")],
    [422, fail("VALIDATION_ERROR", "Request validation failed")],
  ])("shows not-found for %s", async (status, body) => {
    signIn();
    navigation.params = { meetingId: "whatever" };
    mockApi(() => ({ status, body }));
    renderWithProviders(<MeetingDetailView />);
    expect(await screen.findByRole("heading", { name: "Meeting not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Back to meetings/ })).toHaveAttribute("href", "/meetings");
  });

  it("edits the title and description", async () => {
    signIn();
    navigation.params = { meetingId: detail.id };
    let current = detail;
    const calls = mockApi(({ method, body }) => {
      if (method === "PATCH") current = { ...current, ...(body as object) };
      return { body: ok(current) };
    });
    renderWithProviders(<MeetingDetailView />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    const title = within(dialog).getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "Board review (final)");
    await userEvent.clear(within(dialog).getByLabelText("Description"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Board review (final)" })).toBeInTheDocument();
    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.url.pathname).toBe(`/api/v1/meetings/${detail.id}`);
    expect(patch.body).toEqual({ title: "Board review (final)", description: null });
  });

  it.each(["fi", "en-US"])("edits a meeting whose language (%s) isn't one of the form's options", async (code) => {
    // The API accepts any ISO 639 code; the edit form doesn't show the language, so it mustn't block saving.
    signIn();
    const other = meeting({ title: "Helsinki sync", requested_language: code });
    navigation.params = { meetingId: other.id };
    let current = other;
    const calls = mockApi(({ method, body }) => {
      if (method === "PATCH") current = { ...current, ...(body as object) };
      return { body: ok(current) };
    });
    renderWithProviders(<MeetingDetailView />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Title"), " (notes)");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Helsinki sync (notes)" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      title: "Helsinki sync (notes)",
      description: other.description,
    });
  });

  it("deletes after confirmation and returns to the list", async () => {
    signIn();
    navigation.params = { meetingId: detail.id };
    const calls = mockApi(({ method }) => (method === "DELETE" ? { status: 204 } : { body: ok(detail) }));
    const { queryClient } = renderWithProviders(<MeetingDetailView />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
    const confirm = await screen.findByRole("alertdialog");
    expect(confirm).toHaveTextContent("Board review");
    await userEvent.click(within(confirm).getByRole("button", { name: "Delete meeting" }));

    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/meetings"));
    expect(calls.some((c) => c.method === "DELETE" && c.url.pathname.endsWith(detail.id))).toBe(true);
    expect(queryClient.getQueryData(queryKeys.meetings.detail(detail.id))).toBeUndefined();
    // The deleted meeting is never requested again.
    const deleteIndex = calls.findIndex((c) => c.method === "DELETE");
    expect(calls.slice(deleteIndex + 1).filter((c) => c.method === "GET")).toHaveLength(0);
  });
});

describe("create meeting", () => {
  it("validates, creates with auto language, invalidates lists and opens the meeting", async () => {
    signIn();
    const created = meeting({ id: "33333333-3333-3333-3333-333333333333", title: "Kickoff" });
    const calls = mockApi(({ method }) =>
      method === "POST" ? { status: 201, body: ok(created) } : { body: ok(page([])) },
    );
    const { queryClient } = renderWithProviders(
      <>
        <NewMeetingButton />
        <RecentMeetings />
      </>,
    );
    await screen.findByText("Upload your first recording to get started.");
    const listCallsBefore = calls.filter(isList).length;

    await userEvent.click(screen.getAllByRole("button", { name: "New meeting" })[0]);
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create meeting" }));
    expect(await within(dialog).findByText("Title is required")).toBeInTheDocument();

    await userEvent.type(within(dialog).getByLabelText("Title"), "Kickoff");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create meeting" }));

    await waitFor(() => expect(navigation.router.push).toHaveBeenCalledWith(`/meetings/${created.id}`));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ title: "Kickoff", description: null, language: "auto" });
    // The new meeting is cached for the detail page, and the lists were refetched.
    expect(queryClient.getQueryData(queryKeys.meetings.detail(created.id))).toEqual(created);
    await waitFor(() => expect(calls.filter(isList).length).toBeGreaterThan(listCallsBefore));
  });

  it("shows backend validation errors on the field", async () => {
    signIn();
    mockApi(({ method }) =>
      method === "POST"
        ? {
            status: 422,
            body: fail("VALIDATION_ERROR", "Request validation failed", [
              { loc: ["body", "title"], message: "Value error, title is reserved", type: "value_error" },
            ]),
          }
        : { body: ok(page([])) },
    );
    renderWithProviders(<NewMeetingButton />);
    await userEvent.click(screen.getByRole("button", { name: "New meeting" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Reserved");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create meeting" }));
    expect(await within(dialog).findByText("title is reserved")).toBeInTheDocument();
    expect(navigation.router.push).not.toHaveBeenCalled();
  });
});
