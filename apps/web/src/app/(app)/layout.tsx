import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { AppSidebar, getCurrentProfile } from "@/modules/auth";
import { redirect } from "next/navigation";
import React from "react";

export default async function AppLayout({children}: LayoutProps<"/">){
    const profile = await getCurrentProfile();

    // Signed in but deactivated (or without profile): RLS hides the row.
    if (!profile) redirect("/login");

    return (
        <SidebarProvider style={{"--sidebar-width-icon": "calc(4rem - 2px)"} as React.CSSProperties}>
            <AppSidebar fullName={profile.full_name} role={profile.role} />
            <SidebarInset className="bg-background p-6">
                <SidebarTrigger className="mb-4 md:hidden"/>
                {children}
            </SidebarInset>
        </SidebarProvider>
    )
}