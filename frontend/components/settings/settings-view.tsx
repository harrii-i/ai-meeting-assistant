"use client";

import { LogOut } from "lucide-react";
import type { ReactNode } from "react";

import { AppearanceSettings } from "@/components/settings/appearance-settings";
import { PasswordForm } from "@/components/settings/password-form";
import { ProfileForm } from "@/components/settings/profile-form";
import { PageHeader } from "@/components/shared/page-header";
import { ErrorState } from "@/components/shared/states";
import { SystemStatus } from "@/components/system/system-status";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/hooks/use-auth";
import { useCurrentUser } from "@/hooks/use-user";
import { formatDate } from "@/lib/format";

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <section className="grid gap-4 border-t pt-6 md:grid-cols-[16rem_1fr] md:gap-8">
      <div className="space-y-1">
        <h2 className="font-medium">{title}</h2>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

export function SettingsView() {
  const { data: user, error, isPending, refetch } = useCurrentUser();
  const { logout } = useAuth();

  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="Manage your profile, appearance and account." />

      <Section title="Profile" description="Your name as it appears across the workspace.">
        {isPending ? (
          <div className="space-y-4">
            <Skeleton className="h-14" />
            <Skeleton className="h-14" />
          </div>
        ) : user ? (
          <ProfileForm user={user} />
        ) : (
          <ErrorState error={error} onRetry={() => void refetch()} />
        )}
      </Section>

      <Section title="Appearance" description="Choose a theme, or follow your system setting.">
        <AppearanceSettings />
      </Section>

      <Section title="Password" description="Changing your password signs you out on every other device.">
        <PasswordForm />
      </Section>

      <Section title="Account" description="Account status and session.">
        <div className="space-y-4">
          {user && (
            <dl className="grid gap-2 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">Status</dt>
                <dd className="font-medium">{user.is_active ? "Active" : "Deactivated"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Member since</dt>
                <dd className="font-medium">{formatDate(user.created_at)}</dd>
              </div>
            </dl>
          )}
          <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>
            <LogOut aria-hidden /> Log out
          </Button>
        </div>
      </Section>

      <Section title="System" description="Connection to the MeetScribe service.">
        <SystemStatus />
      </Section>

      <p className="border-t pt-6 text-sm text-muted-foreground">
        Notification preferences, integrations and account deletion will be added in a later release.
      </p>
    </div>
  );
}
