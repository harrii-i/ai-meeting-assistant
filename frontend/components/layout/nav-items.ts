import { LayoutDashboard, ListVideo, Settings, Upload, type LucideIcon } from "lucide-react";

import { ROUTES } from "@/lib/constants";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
}

export const NAV_ITEMS: NavItem[] = [
  { href: ROUTES.dashboard, label: "Dashboard", icon: LayoutDashboard },
  { href: ROUTES.meetings, label: "All Meetings", icon: ListVideo },
  { href: ROUTES.upload, label: "Upload Recording", icon: Upload },
  { href: ROUTES.settings, label: "Settings", icon: Settings },
];

export function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}
