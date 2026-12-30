import { useMemo, type ReactNode } from 'react';
import readmeRaw from '../../README.md?raw';
import { CopyButton } from '../components/CopyButton';

const REPO_BLOB = 'https://github.com/swipswaps/foil-cfd-site/blob/main/';
const EVIDENCE_BY_PATH: Record<string, string> = {};
const rawEvidence = import.meta.glob('../../docs/evidence/**/*.{png,svg}', {
  eager: true,
  query: '?url',
  import: 'default',
}) as Record<string, string>;
for (const [key, url] of Object.entries(rawEvidence)) {
  const marker = 'docs/evidence/';
  const index = key.indexOf(marker);
  if (index >= 0) EVIDENCE_BY_PATH[key.slice(index)] = url;
}

interface RenderContext {
  baseUrl: string;
  slugCounts: Map<string, number>;
}

interface TocEntry {
  id: string;
  text: string;
  level: number;
}

interface ListItem {
  text: string[];
  blocks: ReactNode[];
  children: ReactNode[];
}

const INLINE_PATTERN = [
  '\\[!\\[[^\\]]*\\]\\([^)\\s]+\\)\\]\\([^)\\s]+\\)',
  '!\\[[^\\]]*\\]\\([^)\\s]+\\)',
  '\\[[^\\]]+\\]\\([^)\\s]+\\)',
  '`[^`]+`',
  '\\*\\*[^*]+\\*\\*',
  '<https?:\\/\\/[^>]+>',
  'https?:\\/\\/[^\\s<)]+[^\\s<).,;:]',
].join('|');

const LIST_ITEM_RE = /^(\s*)([-*+]|\d+\.)\s+(.*)$/;

function plainText(text: string): string {
  return text
    .replace(/\[!\[([^\]]*)\]\([^)]*\)\]\([^)]*\)/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/<([^>]+)>/g, '$1')
    .trim();
}

function slugify(text: string): string {
  return (
    text
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 80) || 'section'
  );
}

function nextHeadingId(text: string, ctx: RenderContext): string {
  const base = `readme-${slugify(plainText(text))}`;
  const count = ctx.slugCounts.get(base) ?? 0;
  ctx.slugCounts.set(base, count + 1);
  return count === 0 ? base : `${base}-${count + 1}`;
}

function resolveUrl(raw: string, ctx: RenderContext, kind: 'link' | 'image'): string {
  const url = raw.trim();
  if (!url) return '#';
  if (/^(https?:|mailto:|tel:)/i.test(url) || url.startsWith('#')) return url;
  const clean = url.replace(/^\.\//, '');
  if (clean.startsWith('public/')) return `${ctx.baseUrl}${clean.slice('public/'.length)}`;
  if (clean.startsWith('docs/evidence/')) {
    const asset = EVIDENCE_BY_PATH[clean];
    if (asset) return asset;
    if (kind === 'image') {
      return `https://raw.githubusercontent.com/swipswaps/foil-cfd-site/main/${clean}`;
    }
  }
  return `${REPO_BLOB}${clean}`;
}

function renderInline(text: string, ctx: RenderContext, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = new RegExp(INLINE_PATTERN, 'g');
  let last = 0;
  let key = 0;
  let match: RegExpExecArray | null;

  while ((match = re.exec(text))) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    const tokenKey = `${keyPrefix}-${key++}`;

    if (token.startsWith('[![')) {
      const nested = token.match(/^\[!\[([^\]]*)\]\(([^)]*)\)\]\(([^)]*)\)$/);
      if (nested) {
        const [, alt, imagePath, linkPath] = nested;
        const href = resolveUrl(linkPath, ctx, 'link');
        const src = resolveUrl(imagePath, ctx, 'image');
        out.push(
          <a
            key={tokenKey}
            href={href}
            target="_blank"
            rel="noreferrer"
          >
            <img className="readme-img" src={src} alt={alt} loading="lazy" />
          </a>,
        );
      } else {
        out.push(token);
      }
    } else if (token.startsWith('![')) {
      const image = token.match(/^!\[([^\]]*)\]\(([^)]*)\)$/);
      if (image) {
        const [, alt, imagePath] = image;
        out.push(
          <img
            key={tokenKey}
            className="readme-img"
            src={resolveUrl(imagePath, ctx, 'image')}
            alt={alt}
            loading="lazy"
          />,
        );
      } else {
        out.push(token);
      }
    } else if (token.startsWith('[')) {
      const link = token.match(/^\[([^\]]+)\]\(([^)]*)\)$/);
      if (link) {
        const [, label, linkPath] = link;
        const href = resolveUrl(linkPath, ctx, 'link');
        const isExternal = /^https?:/i.test(href) || href.endsWith('.mp4');
        out.push(
          <a
            key={tokenKey}
            href={href}
            target={isExternal ? '_blank' : undefined}
            rel={isExternal ? 'noreferrer' : undefined}
          >
            {renderInline(label, ctx, `${tokenKey}-label`)}
          </a>,
        );
      } else {
        out.push(token);
      }
    } else if (token.startsWith('`')) {
      out.push(<code key={tokenKey}>{token.slice(1, -1)}</code>);
    } else if (token.startsWith('**')) {
      out.push(<strong key={tokenKey}>{renderInline(token.slice(2, -2), ctx, tokenKey)}</strong>);
    } else if (token.startsWith('<')) {
      const url = token.slice(1, -1);
      out.push(
        <a key={tokenKey} href={url} target="_blank" rel="noreferrer">
          {url}
        </a>,
      );
    } else {
      out.push(
        <a key={tokenKey} href={token} target="_blank" rel="noreferrer">
          {token}
        </a>,
      );
    }
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  return (
    <div className="readme-code-block">
      <CopyButton text={code} label="Copy code" copiedLabel="Copied code" className="readme-copy" />
      <pre
        className="readme-pre"
        data-language={language || undefined}
        tabIndex={0}
        role="region"
        aria-label={`Code block: ${language || 'text'}`}
      >
        <code>{code}</code>
      </pre>
    </div>
  );
}

function splitTableRow(line: string): string[] {
  let row = line.trim();
  if (row.startsWith('|')) row = row.slice(1);
  if (row.endsWith('|')) row = row.slice(0, -1);
  return row.split('|').map((cell) => cell.trim());
}

function isTableStart(lines: string[], index: number): boolean {
  const line = lines[index];
  const next = lines[index + 1];
  if (!line || !/^\s*\|/.test(line) || !next) return false;
  return /^\s*\|?[\s:|-]+\|?\s*$/.test(next) && next.includes('-') && next.includes('|');
}

function renderTable(
  lines: string[],
  start: number,
  ctx: RenderContext,
  keyPrefix: string,
): { node: ReactNode; next: number } {
  const header = splitTableRow(lines[start]);
  let index = start + 2;
  const rows: string[][] = [];
  while (index < lines.length && /^\s*\|/.test(lines[index])) {
    rows.push(splitTableRow(lines[index]));
    index += 1;
  }
  return {
    node: (
      <div
        key={keyPrefix}
        className="readme-table-wrap"
        tabIndex={0}
        role="region"
        aria-label={`README table: ${header.map((cell) => plainText(cell)).join(' / ')}`}
      >
        <table className="readme-table">
          <thead>
            <tr>
              {header.map((cell, i) => (
                <th key={`${keyPrefix}-h-${i}`} scope="col">
                  {renderInline(cell, ctx, `${keyPrefix}-h-${i}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={`${keyPrefix}-r-${r}`}>
                {row.map((cell, c) => (
                  <td key={`${keyPrefix}-r-${r}-c-${c}`}>
                    {renderInline(cell, ctx, `${keyPrefix}-r-${r}-c-${c}`)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ),
    next: index,
  };
}

function indentOf(line: string): number {
  const leading = line.match(/^\s*/)?.[0] ?? '';
  return leading.replace(/\t/g, '    ').length;
}

function renderList(
  lines: string[],
  start: number,
  baseIndent: number,
  ctx: RenderContext,
  keyPrefix: string,
): { node: ReactNode; next: number } {
  const first = lines[start].match(LIST_ITEM_RE);
  const ordered = Boolean(first && /^\d+\.$/.test(first[2]));
  const startNumber = first && ordered ? parseInt(first[2], 10) : 1;
  const items: ListItem[] = [];
  let index = start;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      let nextIndex = index + 1;
      while (nextIndex < lines.length && !lines[nextIndex].trim()) nextIndex += 1;
      if (nextIndex >= lines.length) {
        index = nextIndex;
        break;
      }
      const nextLine = lines[nextIndex];
      const nextMatch = nextLine.match(LIST_ITEM_RE);
      const nextIndent = indentOf(nextLine);
      const sameTypeItem =
        nextMatch && nextIndent === baseIndent && /^\d+\.$/.test(nextMatch[2]) === ordered;
      if (!sameTypeItem && nextIndent <= baseIndent) {
        index = nextIndex;
        break;
      }
      index = nextIndex;
      continue;
    }

    const indent = indentOf(line);
    const match = line.match(LIST_ITEM_RE);

    if (indent === baseIndent && match && /^\d+\.$/.test(match[2]) === ordered) {
      items.push({ text: [match[3]], blocks: [], children: [] });
      index += 1;
      continue;
    }

    if (indent > baseIndent && match && items.length) {
      const nested = renderList(lines, index, indent, ctx, `${keyPrefix}-nested-${items.length - 1}`);
      items[items.length - 1].children.push(nested.node);
      index = nested.next;
      continue;
    }

    if (indent > baseIndent && items.length) {
      const current = items[items.length - 1];
      const trimmed = line.trim();
      if (trimmed.startsWith('![')) {
        current.blocks.push(
          <div key={`${keyPrefix}-img-${items.length - 1}-${current.blocks.length}`} className="readme-li-media">
            {renderInline(trimmed, ctx, `${keyPrefix}-img-${items.length - 1}-${current.blocks.length}`)}
          </div>,
        );
      } else {
        current.text.push(trimmed);
      }
      index += 1;
      continue;
    }

    break;
  }

  const children = items.map((item, itemIndex) => (
    <li key={`${keyPrefix}-li-${itemIndex}`}>
      {renderInline(item.text.join(' '), ctx, `${keyPrefix}-li-${itemIndex}-text`)}
      {item.blocks}
      {item.children}
    </li>
  ));
  const node = ordered ? (
    <ol
      className="readme-list readme-ol"
      start={startNumber > 1 ? startNumber : undefined}
    >
      {children}
    </ol>
  ) : (
    <ul className="readme-list readme-ul">{children}</ul>
  );
  return { node, next: index };
}

function renderVideoTag(line: string, ctx: RenderContext, key: string): ReactNode | null {
  if (!/^\s*<video\b/i.test(line)) return null;
  const srcMatch = line.match(/\bsrc=["']([^"']+)["']/i);
  if (!srcMatch) return null;
  const posterMatch = line.match(/\bposter=["']([^"']+)["']/i);
  const titleMatch = line.match(/\b(?:title|aria-label)=["']([^"']+)["']/i);
  const src = resolveUrl(srcMatch[1], ctx, 'image');
  const poster = posterMatch ? resolveUrl(posterMatch[1], ctx, 'image') : undefined;
  const title = titleMatch?.[1];
  return (
    <figure key={key} className="readme-video-figure">
      <video
        controls
        muted={/\bmuted\b/i.test(line)}
        playsInline
        loop={/\bloop\b/i.test(line)}
        preload="metadata"
        poster={poster}
        aria-label={title || 'README video'}
      >
        <source src={src} type="video/mp4" />
      </video>
      {title && <figcaption className="readme-video-caption">{title}</figcaption>}
    </figure>
  );
}

function isBlockStart(lines: string[], index: number): boolean {
  const line = lines[index];
  return (
    /^\s*```/.test(line) ||
    /^#{1,6}\s+/.test(line) ||
    /^\s*([-*_])\s*(\1\s*){2,}$/.test(line) ||
    isTableStart(lines, index) ||
    /^\s*>\s?/.test(line) ||
    /^\s*<video\b/i.test(line) ||
    LIST_ITEM_RE.test(line) ||
    /^( {4}|\t)/.test(line)
  );
}

function renderBlocks(lines: string[], ctx: RenderContext, keyPrefix = 'readme'): ReactNode[] {
  const out: ReactNode[] = [];
  let index = 0;
  let key = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    if (/^\s*```/.test(line)) {
      const language = line.trim().slice(3).trim();
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```/.test(lines[index])) {
        code.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      out.push(<CodeBlock key={`${keyPrefix}-code-${key++}`} code={code.join('\n')} language={language} />);
      continue;
    }

    const video = renderVideoTag(line, ctx, `${keyPrefix}-video-${key++}`);
    if (video) {
      out.push(video);
      index += 1;
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      const level = heading[1].length;
      const text = heading[2].trim();
      const id = nextHeadingId(text, ctx);
      const className = level <= 2 ? 'readme-h2' : level === 3 ? 'readme-h3' : 'readme-h4';
      out.push(
        level <= 2 ? (
          <h3 key={`${keyPrefix}-h-${key++}`} id={id} className={className}>
            {renderInline(text, ctx, `${keyPrefix}-h-${key}`)}
          </h3>
        ) : level === 3 ? (
          <h4 key={`${keyPrefix}-h-${key++}`} id={id} className={className}>
            {renderInline(text, ctx, `${keyPrefix}-h-${key}`)}
          </h4>
        ) : (
          <h5 key={`${keyPrefix}-h-${key++}`} id={id} className={className}>
            {renderInline(text, ctx, `${keyPrefix}-h-${key}`)}
          </h5>
        ),
      );
      index += 1;
      continue;
    }

    if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) {
      out.push(<hr key={`${keyPrefix}-hr-${key++}`} className="readme-hr" />);
      index += 1;
      continue;
    }

    if (isTableStart(lines, index)) {
      const table = renderTable(lines, index, ctx, `${keyPrefix}-table-${key++}`);
      out.push(table.node);
      index = table.next;
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quoted: string[] = [];
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        quoted.push(lines[index].replace(/^\s*>\s?/, ''));
        index += 1;
      }
      out.push(
        <blockquote key={`${keyPrefix}-quote-${key++}`} className="readme-quote">
          {renderInline(quoted.join(' '), ctx, `${keyPrefix}-quote-${key}`)}
        </blockquote>,
      );
      continue;
    }

    if (LIST_ITEM_RE.test(line)) {
      const list = renderList(lines, index, indentOf(line), ctx, `${keyPrefix}-list-${key++}`);
      out.push(list.node);
      index = list.next;
      continue;
    }

    if (/^( {4}|\t)/.test(line)) {
      const code: string[] = [];
      while (index < lines.length && (/^( {4}|\t)/.test(lines[index]) || !lines[index].trim())) {
        if (!lines[index].trim() && (index + 1 >= lines.length || !/^( {4}|\t)/.test(lines[index + 1]))) {
          break;
        }
        code.push(lines[index].replace(/^( {4}|\t)/, ''));
        index += 1;
      }
      out.push(<CodeBlock key={`${keyPrefix}-indent-code-${key++}`} code={code.join('\n')} language="" />);
      continue;
    }

    const paragraph: string[] = [];
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index)) {
      paragraph.push(lines[index].trim());
      index += 1;
    }
    if (paragraph.length) {
      out.push(
        <p key={`${keyPrefix}-p-${key++}`} className="readme-p">
          {renderInline(paragraph.join(' '), ctx, `${keyPrefix}-p-${key}`)}
        </p>,
      );
    } else {
      index += 1;
    }
  }

  return out;
}

function extractToc(markdown: string): TocEntry[] {
  const lines = markdown.split('\n');
  const ctx: RenderContext = { baseUrl: '/', slugCounts: new Map() };
  const entries: TocEntry[] = [];
  let inFence = false;
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (!heading) continue;
    const level = heading[1].length;
    const text = plainText(heading[2].trim());
    entries.push({ id: nextHeadingId(heading[2].trim(), ctx), text, level });
  }
  return entries;
}

function ReadmeToc({ markdown }: { markdown: string }) {
  const entries = useMemo(() => extractToc(markdown), [markdown]);
  const topLevel = entries.filter((entry) => entry.level === 2);
  return (
    <>
      <nav className="readme-quick-jump" aria-label="README key sections">
        {topLevel.map((entry) => (
          <a key={entry.id} href={`#${entry.id}`}>{entry.text}</a>
        ))}
      </nav>
      <details className="readme-toc">
        <summary>On this page ({entries.length} sections)</summary>
        <nav aria-label="README sections">
          <ol>
            {entries.map((entry) => (
              <li key={entry.id} className={`readme-toc-level-${entry.level}`}>
                <a href={`#${entry.id}`}>{entry.text}</a>
              </li>
            ))}
          </ol>
        </nav>
      </details>
    </>
  );
}

function RenderedReadme({ markdown }: { markdown: string }) {
  const blocks = useMemo(() => {
    const baseUrl = import.meta.env.BASE_URL.endsWith('/')
      ? import.meta.env.BASE_URL
      : `${import.meta.env.BASE_URL}/`;
    return renderBlocks(markdown.split('\n'), { baseUrl, slugCounts: new Map() });
  }, [markdown]);
  return <div className="readme-body">{blocks}</div>;
}

export function ReadmeSection() {
  return (
    <section id="readme" className="readme-section" aria-labelledby="readme-title">
      <div className="readme-header">
        <div>
          <h2 id="readme-title" className="readme-title">README</h2>
          <p className="readme-source">
            Rendered directly from <code>README.md</code> at build time — the same source as the repository README.
          </p>
        </div>
        <a
          href="https://github.com/swipswaps/foil-cfd-site/blob/main/README.md"
          target="_blank"
          rel="noreferrer"
          className="readme-link"
        >
          View on GitHub ↗
        </a>
      </div>
      <ReadmeToc markdown={readmeRaw} />
      <RenderedReadme markdown={readmeRaw} />
    </section>
  );
}
