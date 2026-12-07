import 'katex/dist/katex.min.css';

import ReactMarkdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkMath from 'remark-math';
import { stripVectorsInText } from '../utils/latexNormalize';

function normalizeLatexDelimiters(text) {
  return text
    .replace(/\\\[/g, '$$')
    .replace(/\\\]/g, '$$')
    .replace(/\\\(/g, '$')
    .replace(/\\\)/g, '$');
}

export default function MarkdownSolution({ text }) {
  if (!text) {
    return null;
  }

  const normalizedText = stripVectorsInText(normalizeLatexDelimiters(text));

  return (
    <div className="markdown-solution text-sm leading-relaxed text-slate-300">
      <ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[rehypeKatex]}>
        {normalizedText}
      </ReactMarkdown>
    </div>
  );
}
