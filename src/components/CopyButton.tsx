import { useRef, useState } from 'react';

interface Props {
  text: string;
  label?: string;
  copiedLabel?: string;
  className?: string;
}

type CopyState = 'idle' | 'copied' | 'failed';

export function CopyButton({ text, label = 'Copy', copiedLabel = 'Copied', className = '' }: Props) {
  const [state, setState] = useState<CopyState>('idle');
  const timerRef = useRef<number | null>(null);

  const reset = (next: CopyState) => {
    setState(next);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => setState('idle'), next === 'failed' ? 2600 : 1800);
  };

  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      reset('copied');
    } catch {
      reset('failed');
    }
  };

  const textLabel = state === 'copied' ? copiedLabel : state === 'failed' ? 'Copy failed' : label;
  return (
    <button
      type="button"
      className={`copy-btn ${className}`.trim()}
      onClick={onCopy}
      aria-label={state === 'failed' ? 'Copy failed; select the text manually' : textLabel}
      title={state === 'failed' ? 'Clipboard access failed; select the text manually.' : label}
    >
      {textLabel}
    </button>
  );
}
