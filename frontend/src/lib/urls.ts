/** All app requests and downloads stay under the build-time public prefix. */
export const appBase = import.meta.env.BASE_URL;
export function apiUrl(path:string):string {
  if (!path.startsWith('/api/')) throw new Error('Expected an application API path');
  return appBase + path.slice(1);
}
export function apiFetch(path:string, init?:RequestInit):Promise<Response> {
  return fetch(apiUrl(path), init);
}
