import { useEffect, useRef } from 'react';

const SCRIPT = 'https://accounts.google.com/gsi/client';

declare global {
  interface Window { google?: { accounts: { id: {
    initialize(config: { client_id: string; callback: (r: { credential: string }) => void; auto_select?: boolean }): void;
    renderButton(el: HTMLElement, options: Record<string, unknown>): void;
    disableAutoSelect(): void;
  } } } }
}

let loading: Promise<void> | null = null;
function loadGoogle(): Promise<void> {
  if (window.google) return Promise.resolve();
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = SCRIPT; script.async = true;
    script.onload = () => resolve();
    script.onerror = () => { loading = null; script.remove(); reject(new Error('Không tải được Google Sign-In.')); };
    document.head.append(script);
  });
  return loading;
}

export function googleSignOut() { window.google?.accounts.id.disableAutoSelect(); }

export default function GoogleButton({ clientId, onCredential }: { clientId: string; onCredential: (credential: string) => void }) {
  const box = useRef<HTMLDivElement>(null), callback = useRef(onCredential);
  callback.current = onCredential;
  useEffect(() => {
    let alive = true;
    loadGoogle().then(() => {
      if (!alive || !box.current || !window.google) return;
      window.google.accounts.id.initialize({ client_id: clientId, auto_select: false, callback: r => callback.current(r.credential) });
      window.google.accounts.id.renderButton(box.current, { type: 'standard', theme: 'outline', size: 'large', text: 'signin_with', shape: 'rectangular', width: 368, locale: 'vi' });
    }).catch(e => { if (alive && box.current) box.current.textContent = e.message; });
    return () => { alive = false; };
  }, [clientId]);
  return <div ref={box} className="google-button" style={{ minHeight: 44, marginTop: 24, display: 'flex', justifyContent: 'center' }} />;
}
