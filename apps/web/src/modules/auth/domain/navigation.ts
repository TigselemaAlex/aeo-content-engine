import { Database } from "@/lib/database.types";
import { navMessages } from "./messages";

/** Role of a user, as stored in the `user_role` enum: `admin`, `operator` or `video_reviewer`. */
export type Role = Database["public"]["Enums"]["user_role"];

/**
 * One link of the side menu.
 *
 * @property title - Text shown to the user.
 * @property href - Path the link goes to.
 * @property roles - Roles that see the link.
 */
export type NavItem = { title: string; href: string; roles: readonly Role[] };

/**
 * A block of links in the side menu.
 *
 * @property label - Heading above the block; absent for a block without one.
 * @property items - The links of the block, in display order.
 */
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

/**
 * Return the side menu a role gets.
 *
 * Keeps, in each group, only the links whose `roles` include the given role,
 * and drops the groups left empty. The menu only hides links: permissions are
 * enforced by row level security and the database functions, so a hidden link
 * is not a protection. The pages behind the links do not exist yet.
 *
 * @param role - Role of the signed-in user.
 * @returns The groups to show, in display order.
 *
 * @example
 * `admin` sees Work (New video, Review), Clients and Admin (Users, Baseline
 * rules, Metrics). `operator` sees Work (New video, Review) and Clients.
 * `video_reviewer` sees Work (Review only) and Clients.
 *
 * ```ts
 * navFor("video_reviewer").map((group) => group.items.map((item) => item.title));
 * // [["Review"], ["Clients"]]
 * ```
 */
export function navFor(role: Role): NavGroup[] {
  return groups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => item.roles.includes(role)),
    }))
    .filter((group) => group.items.length > 0);
}
