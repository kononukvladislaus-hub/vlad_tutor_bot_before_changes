import { BlockMath, InlineMath } from 'react-katex';
import {
  shouldRenderAsDisplayMath,
  stripVectorLatex,
  stripVectorsInText,
} from '../utils/latexNormalize';

const LATEX_PATTERN = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g;

function parseTextWithLatex(text) {
  const parts = [];
  let lastIndex = 0;
  let match;

  while ((match = LATEX_PATTERN.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push({
        type: 'text',
        content: text.slice(lastIndex, match.index),
      });
    }

    const token = match[0];
    if (token.startsWith('$$')) {
      parts.push({
        type: 'block',
        content: stripVectorLatex(token.slice(2, -2).trim()),
      });
    } else {
      const content = stripVectorLatex(token.slice(1, -1).trim());
      parts.push({
        type: shouldRenderAsDisplayMath(content) ? 'block' : 'inline',
        content,
      });
    }

    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    parts.push({
      type: 'text',
      content: text.slice(lastIndex),
    });
  }

  return parts;
}

function MarkdownImage({ line }) {
  const match = line.trim().match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
  if (!match) {
    return null;
  }

  return (
    <div className="my-3 flex justify-center">
      <img
        src={match[2]}
        alt={match[1] || 'график'}
        className="book-task-image max-w-full rounded-xl bg-white p-2 shadow-lg"
        loading="lazy"
      />
    </div>
  );
}

function LatexParagraph({ text }) {
  const parts = parseTextWithLatex(text);

  return (
    <p className="book-task-paragraph whitespace-pre-wrap break-words">
      {parts.map((part, index) => {
        if (part.type === 'block') {
          return (
            <span key={index} className="my-2 block max-w-full overflow-x-auto">
              <BlockMath math={part.content} />
            </span>
          );
        }

        if (part.type === 'inline') {
          return (
            <span key={index} className="katex-inline book-inline-math">
              <InlineMath math={part.content} />
            </span>
          );
        }

        return <span key={index}>{part.content}</span>;
      })}
    </p>
  );
}

export default function LatexText({ text, inline = false }) {
  if (!text) {
    return null;
  }

  const normalizedText = stripVectorsInText(text);
  const blocks = normalizedText.split(/\n{2,}/);

  const wrapperClass = inline
    ? 'book-answer-inline text-sm leading-relaxed text-inherit'
    : 'space-y-2 text-sm leading-relaxed text-slate-300';

  return (
    <div className={wrapperClass}>
      {blocks.map((block, blockIndex) => {
        const lines = block.split('\n');
        const isImageBlock = lines.length === 1 && /^!\[[^\]]*\]\([^)]+\)$/.test(lines[0].trim());

        if (isImageBlock) {
          return <MarkdownImage key={`img-${blockIndex}`} line={lines[0]} />;
        }

        return (
          <LatexParagraph key={`p-${blockIndex}`} text={block} />
        );
      })}
    </div>
  );
}
