import { useCallback, useEffect, useState } from 'react';
import { backendFetch } from '../lib/backendFetch';

export type SketchForgeStatus = 'probing' | 'online' | 'offline';

const EDITOR_URL = 'http://127.0.0.1:8090';

function canProbeEditor(): boolean {
  if (typeof window === 'undefined') return false;
  const host = window.location.hostname.replace(/^\[|\]$/g, '').toLowerCase();
  if (host === 'localhost' || host === '127.0.0.1' || host === '::1') return true;
  if (host.endsWith('.local') || host.endsWith('.ts.net')) return true;
  if (/^10\./.test(host) || /^192\.168\./.test(host) || /^169\.254\./.test(host)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(host)) return true;
  return host.includes(':') && (host.startsWith('fc') || host.startsWith('fd') || host.startsWith('fe80'));
}

async function probe(timeoutMs = 1500): Promise<boolean> {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await backendFetch(EDITOR_URL, {
      method: 'GET',
      mode: 'no-cors',
      signal: ctrl.signal,
      cache: 'no-store',
    });
    return res.type === 'opaque' || res.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

export function useSketchForgeProbe(enabled = true) {
  const [status, setStatus] = useState<SketchForgeStatus>(() => canProbeEditor() ? 'probing' : 'offline');
  const [url] = useState(EDITOR_URL);

  const runProbe = useCallback(async (): Promise<SketchForgeStatus> => {
    if (!canProbeEditor()) return 'offline';
    const ok = await probe();
    return ok ? 'online' : 'offline';
  }, []);

  const run = useCallback(async () => {
    setStatus('probing');
    setStatus(await runProbe());
  }, [runProbe]);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    runProbe().then((next) => {
      if (active) setStatus(next);
    });
    return () => { active = false; };
  }, [enabled, runProbe]);

  return { status, url, probe: run };
}
