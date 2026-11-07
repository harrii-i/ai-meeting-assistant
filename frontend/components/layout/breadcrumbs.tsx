"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment } from "react";

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { useMeeting } from "@/hooks/use-meetings";
import { ROUTES } from "@/lib/constants";

const SECTION_LABELS: Record<string, string> = {
  dashboard: "Dashboard",
  meetings: "Meetings",
  upload: "Upload recording",
  settings: "Settings",
};

function MeetingCrumb({ id }: { id: string }) {
  // Same query as the detail page, so this is served from cache — no extra request.
  const { data, isError } = useMeeting(id);
  return <span className="block max-w-[16rem] truncate">{data?.title ?? (isError ? "Not found" : "Meeting")}</span>;
}

/** Breadcrumbs derived from the URL: Section › (meeting title). */
export function Breadcrumbs() {
  const segments = usePathname().split("/").filter(Boolean);
  const section = segments[0];
  if (!section || !SECTION_LABELS[section]) return null;

  const crumbs = [{ href: `/${section}`, label: <>{SECTION_LABELS[section]}</> }];
  if (section === "meetings" && segments[1]) {
    crumbs.push({ href: ROUTES.meeting(segments[1]), label: <MeetingCrumb id={segments[1]} /> });
  }

  return (
    <Breadcrumb className="min-w-0">
      <BreadcrumbList className="flex-nowrap">
        {crumbs.map((crumb, i) => (
          <Fragment key={crumb.href}>
            {i > 0 && <BreadcrumbSeparator />}
            <BreadcrumbItem className="min-w-0">
              {i === crumbs.length - 1 ? (
                <BreadcrumbPage className="truncate">{crumb.label}</BreadcrumbPage>
              ) : (
                <BreadcrumbLink render={<Link href={crumb.href} />}>{crumb.label}</BreadcrumbLink>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
