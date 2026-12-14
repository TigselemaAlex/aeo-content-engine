/**
 * Public server-side API of the auth module: the lookup of the current profile,
 * which needs the server and cannot be imported from browser code. Other code
 * imports server-only auth functions only from here.
 *
 * @module
 */
export { getCurrentProfile } from "./server/queries";
