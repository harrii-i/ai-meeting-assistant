import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { PasswordForm } from "@/components/settings/password-form";
import { ProfileForm } from "@/components/settings/profile-form";
import { queryKeys } from "@/lib/query-keys";
import { useAuthStore } from "@/stores/auth-store";

import { fail, mockApi, ok, renderWithProviders, signIn, testUser } from "../utils";

describe("ProfileForm", () => {
  it("only sends editable fields and updates the cached user", async () => {
    signIn();
    const calls = mockApi(({ body }) => ({ body: ok({ ...testUser, ...(body as object) }) }));
    const { queryClient } = renderWithProviders(<ProfileForm user={testUser} />);
    expect(screen.getByLabelText("Email")).toBeDisabled();
    const save = screen.getByRole("button", { name: "Save changes" });
    expect(save).toBeDisabled(); // nothing changed yet

    const name = screen.getByLabelText("Full name");
    await userEvent.clear(name);
    await userEvent.type(name, "Ada King");
    await userEvent.click(save);

    await waitFor(() => expect(queryClient.getQueryData(queryKeys.user.me)).toMatchObject({ full_name: "Ada King" }));
    expect(calls[0]).toMatchObject({ method: "PATCH", body: { full_name: "Ada King" } });
    expect(calls[0].url.pathname).toBe("/api/v1/users/me");
  });

  it("requires a name", async () => {
    signIn();
    const calls = mockApi(() => undefined);
    renderWithProviders(<ProfileForm user={testUser} />);
    await userEvent.clear(screen.getByLabelText("Full name"));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Full name is required")).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });
});

describe("PasswordForm", () => {
  async function fill(current: string, next: string, confirm = next) {
    await userEvent.type(screen.getByLabelText("Current password", { selector: "input" }), current);
    await userEvent.type(screen.getByLabelText("New password", { selector: "input" }), next);
    await userEvent.type(screen.getByLabelText("Confirm new password", { selector: "input" }), confirm);
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  }

  it("maps INVALID_CURRENT_PASSWORD onto the field", async () => {
    signIn();
    mockApi(() => ({ status: 400, body: fail("INVALID_CURRENT_PASSWORD", "Current password is incorrect") }));
    renderWithProviders(<PasswordForm />);
    await fill("Wrong-pass-1", "Brand-new-pass-9");
    expect(await screen.findByText("Current password is incorrect")).toBeInTheDocument();
  });

  it("stores the new session's access token on success", async () => {
    signIn("old-token");
    const calls = mockApi(() => ({
      body: ok({ access_token: "new-token", token_type: "bearer", expires_in: 900, user: testUser }),
    }));
    renderWithProviders(<PasswordForm />);
    await fill("Analytical1", "Brand-new-pass-9");
    await waitFor(() => expect(useAuthStore.getState().accessToken).toBe("new-token"));
    expect(calls[0].body).toEqual({ current_password: "Analytical1", new_password: "Brand-new-pass-9" });
  });

  it("validates locally before calling the API", async () => {
    signIn();
    const calls = mockApi(() => undefined);
    renderWithProviders(<PasswordForm />);
    await fill("Analytical1", "weak", "weak");
    expect(await screen.findByText("Use at least 8 characters")).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });
});
