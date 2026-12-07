import { useMemo } from 'react';
import 'katex/dist/katex.min.css';
import { BlockMath, InlineMath } from 'react-katex';
import { htmlSupSubToLatex, isMathElement, mathmlElementToLatex } from '../utils/mathmlToLatex';
import { stripVectorLatex, shouldRenderAsDisplayMath } from '../utils/latexNormalize';

const BLOCK_TAGS = new Set([
  'P',
  'DIV',
  'TABLE',
  'TR',
  'TD',
  'TH',
  'UL',
  'OL',
  'LI',
  'H1',
  'H2',
  'H3',
  'H4',
  'BR',
]);

function isBlockElement(node) {
  return node.nodeType === Node.ELEMENT_NODE && BLOCK_TAGS.has(node.tagName);
}

function renderInlineMath(latex, key) {
  const trimmed = stripVectorLatex((latex || '').trim());
  if (!trimmed) {
    return null;
  }

  // Длинные формулы из ФИПИ (геометрия/неравенства) — блоком, иначе обрезаются.
  if (shouldRenderAsDisplayMath(trimmed)) {
    return renderBlockMath(trimmed, key);
  }

  return (
    <span key={key} className="fipi-inline-math">
      <InlineMath math={trimmed} />
    </span>
  );
}

function renderBlockMath(latex, key) {
  const trimmed = stripVectorLatex((latex || '').trim());
  if (!trimmed) {
    return null;
  }

  return (
    <div key={key} className="fipi-block-math my-2 overflow-x-auto">
      <BlockMath math={trimmed} />
    </div>
  );
}

function appendTextWithLatex(text, parts) {
  if (!text) return;

  const pattern = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g;
  let lastIndex = 0;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push({ type: 'text', content: text.slice(lastIndex, match.index) });
    }
    const token = match[0];
    if (token.startsWith('$$')) {
      parts.push({ type: 'math', latex: token.slice(2, -2).trim(), display: true });
    } else {
      parts.push({ type: 'math', latex: token.slice(1, -1).trim(), display: false });
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    parts.push({ type: 'text', content: text.slice(lastIndex) });
  }
}

function collectInlineParts(node, parts) {
  if (!node) return;

  if (node.nodeType === Node.TEXT_NODE) {
    appendTextWithLatex(node.textContent, parts);
    return;
  }

  if (node.nodeType !== Node.ELEMENT_NODE) {
    return;
  }

  const tag = node.tagName.toLowerCase();

  if (isMathElement(node)) {
    parts.push({ type: 'math', latex: mathmlElementToLatex(node) });
    return;
  }

  if (tag === 'sup' || tag === 'sub') {
    parts.push({ type: 'math', latex: htmlSupSubToLatex(node) });
    return;
  }

  if (tag === 'img') {
    parts.push({
      type: 'image',
      src: node.getAttribute('src') || '',
      alt: node.getAttribute('alt') || 'график',
    });
    return;
  }

  node.childNodes.forEach((child) => collectInlineParts(child, parts));
}

function renderInlineParts(parts, keyPrefix) {
  return parts.map((part, index) => {
    const key = `${keyPrefix}-${index}`;
    if (part.type === 'text') {
      return <span key={key}>{part.content}</span>;
    }
    if (part.type === 'math') {
      if (part.display) {
        return renderBlockMath(part.latex, key);
      }
      return renderInlineMath(part.latex, key);
    }
    if (part.type === 'image') {
      return (
        <span key={key} className="my-3 block w-full">
          <img
            src={part.src}
            alt={part.alt}
            className="fipi-task-image mx-auto block h-auto max-w-full rounded-xl bg-white object-contain p-2 shadow-lg"
            loading="lazy"
          />
        </span>
      );
    }
    return null;
  });
}

function renderNode(node, keyPrefix) {
  if (!node) return null;

  if (node.nodeType === Node.TEXT_NODE) {
    const text = node.textContent;
    return text ? <span key={keyPrefix}>{text}</span> : null;
  }

  if (node.nodeType !== Node.ELEMENT_NODE) {
    return null;
  }

  const tag = node.tagName.toLowerCase();

  if (isMathElement(node)) {
    const latex = mathmlElementToLatex(node);
    const displayStyle = node.querySelector('[displaystyle="true"]');
    if (displayStyle) {
      return renderBlockMath(latex, keyPrefix);
    }
    return renderInlineMath(latex, keyPrefix);
  }

  if (tag === 'img') {
    return (
      <div key={keyPrefix} className="my-3 flex justify-center">
        <img
          src={node.getAttribute('src') || ''}
          alt={node.getAttribute('alt') || 'график'}
          className="fipi-task-image h-auto max-w-full rounded-xl bg-white object-contain p-2 shadow-lg"
          loading="lazy"
        />
      </div>
    );
  }

  if (tag === 'br') {
    return <br key={keyPrefix} />;
  }

  if (tag === 'table') {
    return (
      <table
        key={keyPrefix}
        className="my-2 w-full border-collapse"
        dangerouslySetInnerHTML={{ __html: node.innerHTML }}
      />
    );
  }

  if (tag === 'p' || tag === 'div') {
    const parts = [];
    node.childNodes.forEach((child) => collectInlineParts(child, parts));
    const className = tag === 'p' ? 'my-2' : 'my-1';
    return (
      <p key={keyPrefix} className={className}>
        {renderInlineParts(parts, keyPrefix)}
      </p>
    );
  }

  if (tag === 'span' || tag === 'u' || tag === 'b' || tag === 'i' || tag === 'strong' || tag === 'em') {
    const parts = [];
    node.childNodes.forEach((child) => collectInlineParts(child, parts));
    return (
      <span key={keyPrefix}>
        {renderInlineParts(parts, keyPrefix)}
      </span>
    );
  }

  if (isBlockElement(node)) {
    return (
      <div key={keyPrefix}>
        {Array.from(node.childNodes).map((child, index) =>
          renderNode(child, `${keyPrefix}-${index}`))}
      </div>
    );
  }

  const parts = [];
  node.childNodes.forEach((child) => collectInlineParts(child, parts));
  return (
    <span key={keyPrefix}>
      {renderInlineParts(parts, keyPrefix)}
    </span>
  );
}

function parseFipiDocument(html) {
  if (!html) return [];

  const doc = new DOMParser().parseFromString(`<div id="fipi-root">${html}</div>`, 'text/html');
  const root = doc.getElementById('fipi-root');
  if (!root) return [];

  return Array.from(root.childNodes)
    .map((node, index) => renderNode(node, `root-${index}`))
    .filter(Boolean);
}

export default function FipiHtmlContent({ html }) {
  const content = useMemo(() => parseFipiDocument(html), [html]);

  if (!content.length) {
    return null;
  }

  return (
    <div className="fipi-task-content space-y-1 text-[15px] leading-relaxed text-slate-200">
      {content}
    </div>
  );
}
