import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { AuthGuard } from "@/components/auth/auth-guard";
import { GuestGuard } from "@/components/auth/guest-guard";
import { LoginForm } from "@/components/auth/login-form";
import { RegisterForm } from "@/components/auth/register-form";
import { useAuth } from "@/hooks/use-auth";
import { queryKeys } from "@/lib/query-keys";
import { useAuthStore } from "@/stores/auth-store";

import { navigation } from "../navigation-mock";
import { fail, mockApi, ok, renderWithProviders, signIn, testUser } from "../utils";

const session = ok({ access_token: "tok", token_type: "bearer", expires_in: 900, user: testUser });

describe("LoginForm", () => {
  it("validates before calling the API", async () => {
    const calls = mockApi(() => undefined);
    renderWithProviders(<LoginForm />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Email is required")).toBeInTheDocument();
    expect(screen.getByText("Password is required")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
    expect(calls).toHaveLength(0);
  });

  it("shows invalid credentials without starting a session", async () => {
    mockApi(() => ({ status: 401, body: fail("INVALID_CREDENTIALS", "Invalid email or password") }));
    renderWithProviders(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password", { selector: "input" }), "wrong-pass-1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(useAuthStore.getState().status).not.toBe("authenticated");
  });

  it("starts a session and caches the user on success", async () => {
    const calls = mockApi(() => ({ body: session }));
    const { queryClient } = renderWithProviders(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Email"), "ADA@example.com ");
    await userEvent.type(screen.getByLabelText("Password", { selector: "input" }), "Analytical1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(useAuthStore.getState().status).toBe("authenticated"));
    expect(calls[0].body).toEqual({ email: "ADA@example.com", password: "Analytical1" });
    expect(useAuthStore.getState().accessToken).toBe("tok");
    expect(queryClient.getQueryData(queryKeys.user.me)).toEqual(testUser);
  });

  it("toggles password visibility", async () => {
    renderWithProviders(<LoginForm />);
    const input = screen.getByLabelText("Password", { selector: "input" });
    expect(input).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(input).toHaveAttribute("type", "text");
  });
});

describe("RegisterForm", () => {
  it("validates confirmation and password strength", async () => {
    renderWithProviders(<RegisterForm />);
    await userEvent.type(screen.getByLabelText("Full name"), "Ada");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password", { selector: "input" }), "lettersonly");
    await userEvent.type(screen.getByLabelText("Confirm password", { selector: "input" }), "different");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Include at least one letter and one number")).toBeInTheDocument();
    expect(screen.getByText("Passwords do not match")).toBeInTheDocument();
  });

  it("maps server field errors onto the form and registers successfully", async () => {
    let first = true;
    const calls = mockApi(() => {
      if (first) {
        first = false;
        return { status: 409, body: fail("EMAIL_ALREADY_REGISTERED", "An account with this email already exists") };
      }
      return { status: 201, body: session };
    });
    renderWithProviders(<RegisterForm />);
    await userEvent.type(screen.getByLabelText("Full name"), "Ada");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password", { selector: "input" }), "Analytical1");
    await userEvent.type(screen.getByLabelText("Confirm password", { selector: "input" }), "Analytical1");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already exists");

    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(useAuthStore.getState().status).toBe("authenticated"));
    // confirm_password is client-only; the backend rejects unknown fields.
    expect(calls[1].body).toEqual({ full_name: "Ada", email: "ada@example.com", password: "Analytical1" });
  });
});

describe("route guards", () => {
  it("AuthGuard shows a loader while the session is restored, then the app", async () => {
    mockApi(() => ({ body: session }));
    renderWithProviders(
      <AuthGuard>
        <p>secret</p>
      </AuthGuard>,
      { withAuth: true },
    );
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
    expect(await screen.findByText("secret")).toBeInTheDocument();
  });

  it("AuthGuard redirects to login with the current path when there is no session", async () => {
    mockApi(() => ({ status: 401, body: fail("REFRESH_TOKEN_MISSING") }));
    navigation.pathname = "/meetings";
    window.history.replaceState(null, "", "/meetings?status=completed");
    renderWithProviders(
      <AuthGuard>
        <p>secret</p>
      </AuthGuard>,
      { withAuth: true },
    );
    await waitFor(() =>
      expect(navigation.router.replace).toHaveBeenCalledWith("/login?next=%2Fmeetings%3Fstatus%3Dcompleted"),
    );
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
    window.history.replaceState(null, "", "/");
  });

  it("AuthGuard shows a connectivity error with retry when the API is unreachable", async () => {
    let online = false;
    mockApi(() => (online ? { body: session } : Promise.reject(new TypeError("Failed to fetch"))));
    renderWithProviders(
      <AuthGuard>
        <p>secret</p>
      </AuthGuard>,
      { withAuth: true },
    );
    expect(await screen.findByText("Can't reach MeetScribe")).toBeInTheDocument();
    online = true;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("secret")).toBeInTheDocument();
  });

  it("GuestGuard sends signed-in users to a safe `next` path", async () => {
    signIn();
    navigation.search = "next=%2Fmeetings%3Fpage%3D2";
    renderWithProviders(
      <GuestGuard>
        <p>login form</p>
      </GuestGuard>,
      { withAuth: true },
    );
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/meetings?page=2"));

    navigation.router.replace.mockReset();
    navigation.search = "next=%2F%2Fevil.com";
    renderWithProviders(
      <GuestGuard>
        <p>login form</p>
      </GuestGuard>,
      { withAuth: true },
    );
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/dashboard"));
  });

  it("GuestGuard shows the form when signed out", async () => {
    mockApi(() => ({ status: 401, body: fail("REFRESH_TOKEN_MISSING") }));
    renderWithProviders(
      <GuestGuard>
        <p>login form</p>
      </GuestGuard>,
      { withAuth: true },
    );
    expect(await screen.findByText("login form")).toBeInTheDocument();
  });
});

describe("logout", () => {
  function LogoutButton() {
    const { logout } = useAuth();
    return <button onClick={() => logout.mutate()}>Log out</button>;
  }

  it("revokes the refresh cookie, clears the session and cached data", async () => {
    signIn();
    const calls = mockApi(() => ({ body: ok(null, "Logged out successfully") }));
    const { queryClient } = renderWithProviders(<LogoutButton />, { withAuth: true });
    queryClient.setQueryData(queryKeys.user.me, testUser);
    await userEvent.click(screen.getByRole("button", { name: "Log out" }));
    await waitFor(() => expect(useAuthStore.getState().status).toBe("unauthenticated"));
    expect(calls[0]).toMatchObject({ method: "POST" });
    expect(calls[0].url.pathname).toBe("/api/v1/auth/logout");
    expect(queryClient.getQueryData(queryKeys.user.me)).toBeUndefined();
  });

  it("still signs out locally when the server is unreachable", async () => {
    signIn();
    mockApi(() => Promise.reject(new TypeError("offline")));
    renderWithProviders(<LogoutButton />, { withAuth: true });
    await userEvent.click(screen.getByRole("button", { name: "Log out" }));
    await waitFor(() => expect(useAuthStore.getState().status).toBe("unauthenticated"));
  });
});
