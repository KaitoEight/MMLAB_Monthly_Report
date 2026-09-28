import {appBase} from './urls';

export const viewPaths = {
  overview: 'dashboard',
  reports: 'reports',
  members: 'member',
  monthly: 'monthly',
  documents: 'documents',
} as const;

export type AppView = keyof typeof viewPaths;

export function viewFromPath(pathname: string): AppView {
  const base = appBase.endsWith('/') ? appBase : `${appBase}/`;
  if (!pathname.startsWith(base)) return 'overview';
  const segment = pathname.slice(base.length).replace(/\/$/, '');
  return (Object.keys(viewPaths) as AppView[]).find(view => viewPaths[view] === segment) ?? 'overview';
}

export function pathForView(view: AppView): string {
  return appBase + viewPaths[view];
}
