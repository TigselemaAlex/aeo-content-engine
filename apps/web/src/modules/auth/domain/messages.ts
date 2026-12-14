/**
 * UI texts of the login form, in English, kept in one place so they are easy to change.
 *
 * `wrongCredentials` is for a bad email or password only; `signInFailed` is
 * for any other failure (Supabase down, too many attempts); `accessDenied` is
 * for a valid login whose account is deactivated or has no profile.
 */
export const authMessages = {
  title: "Sign in",
  subtitle: "Use the account your admin created for you.",
  email: "Email",
  password: "Password",
  submit: "Sign in",
  submitting: "Signing in...",
  invalidInput: "Enter your email and password.",
  wrongCredentials: "Wrong email or password.",
  signInFailed: "Could not sign in. Try again.",
  accessDenied: "Your account has no access. Ask an admin.",
} as const;

/** UI texts of the side menu and the home page, in English. */
export const navMessages = {
  appName: "Content Engine",
  work: "Work",
  newVideo: "New video",
  review: "Review",
  clients: "Clients",
  admin: "Admin",
  users: "Users",
  baseline: "Baseline rules",
  metrics: "Metrics",
  signOut: "Sign out",
  collapse: "Collapse sidebar",
  expand: "Expand sidebar",
  homeHint: "Pick a section in the menu.",
} as const;
