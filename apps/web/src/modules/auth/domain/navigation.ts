import { Database } from "@/lib/database.types";
import { navMessages } from "./messages";

export type Role = Database["public"]["Enums"]["user_role"];

export type NavItem = { title: string; href: string; roles: readonly Role[] };
export type NavGroup = { label?: string; items: NavItem[] };

// The menu only hides links; permissions live in RLS and the rpc functions
const groups: NavGroup[] = [
  {
    label: navMessages.work,
    items: [
      {
        title: navMessages.newVideo,
        href: "/jobs/new",
        roles: ["admin", "operator"],
      },
      {
        title: navMessages.review,
        href: "/jobs",
        roles: ["admin", "operator", "video_reviewer"],
      },
    ],
  },
  {
    items: [
      {
        title: navMessages.clients,
        href: "/clients",
        roles: ["admin", "operator", "video_reviewer"],
      },
    ],
  },
  {
    label: navMessages.admin,
    items: [
      { title: navMessages.users, href: "/admin/users", roles: ["admin"] },
      {
        title: navMessages.baseline,
        href: "/admin/baseline",
        roles: ["admin"],
      },
      {
        title: navMessages.metrics,
        href: "/admin/metrics",
        roles: ["admin"],
      },
    ],
  },
];

export function navFor(role: Role): NavGroup[] {
  return groups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => item.roles.includes(role)),
    }))
    .filter((group) => group.items.length > 0);
}
