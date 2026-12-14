/**
 * Shared helpers for the web app.
 *
 * `cn` joins CSS class names, skips falsy values and, when two Tailwind
 * classes clash, keeps the last one; the shadcn components import it from here.
 *
 * @example
 * cn("px-2 text-xs", false && "hidden", "px-4"); // "text-xs px-4"
 *
 * @module
 */
export { cn } from "cn";
