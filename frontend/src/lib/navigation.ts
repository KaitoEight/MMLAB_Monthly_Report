import {appBase} from './urls';

export const viewPaths = {
  reports: 'reports',
  ncs: 'ncs',
  members: 'member',
  monthly: 'monthly',
  data: 'data',
  attendance: 'attendance',
  config: 'config',
} as const;

export type AppView = keyof typeof viewPaths;

export function viewFromPath(pathname: string): AppView {
  const base = appBase.endsWith('/') ? appBase : `${appBase}/`;
  if (!pathname.startsWith(base)) return 'reports';
  const segment = pathname.slice(base.length).replace(/\/$/, '');
  if(segment==='dashboard')return 'reports';
  if(segment==='documents')return 'monthly';
  if(segment==='deleted'||segment==='duplicates')return 'data';  // the two tabs merged into Quản lý dữ liệu nhập
  return (Object.keys(viewPaths) as AppView[]).find(view => viewPaths[view] === segment) ?? 'reports';
}

export function pathForView(view: AppView): string {
  return appBase + viewPaths[view];
}
