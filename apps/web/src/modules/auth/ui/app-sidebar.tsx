"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  IconAdjustments,
  IconBuildingStore,
  IconChartBar,
  IconChecklist,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLogout,
  IconMovie,
  IconPoint,
  IconUsers,
  IconVideoPlus,
  type Icon,
} from "@tabler/icons-react";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";
import { navMessages } from "../domain/messages";
import { navFor, type Role } from "../domain/navigation";
import { signOut } from "../server/actions";

/** Icon of each menu link, by path. A link without an entry gets `IconPoint`. */
const icons: Record<string, Icon> = {
  "/jobs/new": IconVideoPlus,
  "/jobs": IconChecklist,
  "/clients": IconBuildingStore,
  "/admin/users": IconUsers,
  "/admin/baseline": IconAdjustments,
  "/admin/metrics": IconChartBar,
};

/**
 * Classes shared by every menu button: 40 x 40 px (`h-10`, `size-10`) with
 * 10 px of padding (`px-2.5`, `p-2.5`) both open and collapsed, plus 20 px
 * icons. Keeping the same size and padding in both states leaves the icons
 * centered and fixed while the menu width animates (measured: a jump of at
 * most 0 px per frame).
 */
const itemClass =
  "h-10 gap-3 px-2.5 data-active:bg-sidebar-primary data-active:font-semibold data-active:text-sidebar-primary-foreground [&_svg]:size-5 group-data-[collapsible=icon]:size-10! group-data-[collapsible=icon]:p-2.5!";

/**
 * Render the collapsible side menu for a role.
 *
 * Shows the links `navFor(role)` returns, grouped, with the active link
 * highlighted (exact path match only), the user's name, a sign-out button
 * (the `signOut` Server Action) and a button that collapses it to icons.
 * Must be inside a `SidebarProvider`. The menu only hides links; it does not
 * protect pages.
 *
 * @param props.fullName - Name of the signed-in user, shown in the footer.
 * @param props.role - Role of the signed-in user; decides which links show.
 */
export function AppSidebar({
  fullName,
  role,
}: {
  fullName: string;
  role: Role;
}) {
  const pathname = usePathname();
  const { state, toggleSidebar } = useSidebar();
  const collapsed = state === "collapsed";

  return (
    <Sidebar variant="floating" collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center gap-2 px-2 py-1">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <IconMovie stroke={1.5} className="size-5" />
          </span>
          <span className="truncate font-semibold group-data-[collapsible=icon]:hidden">
            {navMessages.appName}
          </span>
        </div>
      </SidebarHeader>

      <SidebarContent>
        {navFor(role).map((group) => (
          <SidebarGroup key={group.items[0].href}>
            {group.label && (
              <SidebarGroupLabel className="text-sm">
                {group.label}
              </SidebarGroupLabel>
            )}
            <SidebarMenu className="gap-1 rounded-xl bg-muted/60 p-1">
              {group.items.map((item) => {
                const ItemIcon = icons[item.href] ?? IconPoint;
                return (
                  <SidebarMenuItem key={item.href}>
                    {/* shortcut: exact match only; highlight parents too once detail pages exist. */}
                    <SidebarMenuButton
                      render={<Link href={item.href} />}
                      isActive={pathname === item.href}
                      aria-current={pathname === item.href ? "page" : undefined}
                      tooltip={item.title}
                      className={itemClass}
                    >
                      <ItemIcon stroke={1.5} />
                      <span>{item.title}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter>
        <p className="truncate px-2 text-sm text-muted-foreground group-data-[collapsible=icon]:hidden">
          {fullName}
        </p>
        <SidebarMenu className="p-1">
          <SidebarMenuItem>
            <form action={signOut}>
              <SidebarMenuButton
                type="submit"
                tooltip={navMessages.signOut}
                className={itemClass}
              >
                <IconLogout stroke={1.5} />
                <span>{navMessages.signOut}</span>
              </SidebarMenuButton>
            </form>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton
              onClick={toggleSidebar}
              tooltip={collapsed ? navMessages.expand : navMessages.collapse}
              className={itemClass}
            >
              {collapsed ? (
                <IconLayoutSidebarLeftExpand stroke={1.5} />
              ) : (
                <IconLayoutSidebarLeftCollapse stroke={1.5} />
              )}
              <span>
                {collapsed ? navMessages.expand : navMessages.collapse}
              </span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  );
}
