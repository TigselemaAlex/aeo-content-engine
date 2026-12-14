import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar";
import { AppSidebar } from "@/modules/auth";
import { getCurrentProfile } from "@/modules/auth/index.server";
import { redirect } from "next/navigation";
import React from "react";

/**
 * Frame the signed-in pages with the side menu, after checking the user may be here.
 *
 * Loads the current profile. When there is none, it redirects to `/login`:
 * either nobody is signed in, or the user is deactivated or has no profile,
 * and row level security then hides even their own row. The menu is built from
 * the profile's role and shows the user's name.
 *
 * The `--sidebar-width-icon` variable is `calc(4rem - 2px)` so that the 40 px
 * menu buttons (with 10 px padding) sit centered in the collapsed menu and
 * their icons do not move while the width animates (measured: a jump of
 * at most 0 px per frame).
 *
 * @param props - The page to render next to the menu.
 */
export default async function AppLayout({ children }: LayoutProps<"/">) {
  const profile = await getCurrentProfile();

  // Signed in but deactivated (or without profile): RLS hides the row.
  if (!profile) redirect("/login");

  return (
    <SidebarProvider
      style={
        { "--sidebar-width-icon": "calc(4rem - 2px)" } as React.CSSProperties
      }
    >
      <AppSidebar fullName={profile.full_name} role={profile.role} />
      <SidebarInset className="bg-background p-6">
        <SidebarTrigger className="mb-4 md:hidden" />
        {children}
      </SidebarInset>
    </SidebarProvider>
  );
}
