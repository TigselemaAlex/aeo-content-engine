import type { Metadata } from "next";
import { Geist_Mono, Manrope } from "next/font/google";
import "./globals.css";

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

/** Page title shown in the browser tab for every route. */
export const metadata: Metadata = {
  title: "Content Engine",
};

/**
 * Wrap every page in the `html` and `body` tags, with the Manrope and Geist Mono fonts loaded.
 *
 * The fonts are exposed as the CSS variables `--font-manrope` and
 * `--font-geist-mono`. The page language is English.
 *
 * @param props - The children to render inside `body`.
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${manrope.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
