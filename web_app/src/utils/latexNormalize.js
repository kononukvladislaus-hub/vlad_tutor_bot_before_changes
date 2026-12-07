/**
 * Удаление векторных стрелок: \vec{a} → a, \overrightarrow{AB} → AB.
 * Разделение слипшихся функций: \lnx → \ln x (иначе KaTeX рисует красный \lnx).
 * Разделение \cdotb / \angleABC → \cdot b / \angle ABC.
 */

const LATEX_SEGMENT = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g;

/** Длинные имена первыми, чтобы \arcsin не стал \arc sin. */
const STUCK_FUNCTION_RE =
  /\\(arcsin|arccos|arctan|arcctg|sinh|cosh|tanh|ln|log|lg|sin|cos|tan|cot|sec|csc|ctg|tg|exp)(?=[A-Za-z])/g;

export function separateStuckFunctions(latex) {
  if (!latex) return latex;
  return latex.replace(STUCK_FUNCTION_RE, '\\$1 ');
}

/** Типичные опечатки/склейки из Word/ФИПИ, из‑за которых KaTeX краснеет. */
export function fixStuckLatexCommands(latex) {
  if (!latex) return latex;

  let result = latex;
  result = result.replace(/\\angel/gi, '\\angle');
  result = result.replace(/\\anlge/gi, '\\angle');
  // \cdotb → \cdot b; \cdotKH → \cdot KH
  result = result.replace(/\\cdot(?=[A-Za-z])/g, '\\cdot ');
  // \angleABC → \angle ABC (∠ — символ, буквы вершин — обычный текст)
  result = result.replace(/\\angle(?=[A-Za-z])/g, '\\angle ');
  // \triangleABC → \triangle ABC
  result = result.replace(/\\triangle(?=[A-Za-z])/g, '\\triangle ');
  return result;
}

export function stripVectorLatex(latex) {
  if (!latex) return latex;

  let result = latex;
  result = result.replace(/\\overrightarrow\s*\{([^{}]+)\}/g, '$1');
  result = result.replace(/\\vec\s*\{([^{}]+)\}/g, '$1');
  result = result.replace(/\\vec\s+([A-Za-z0-9]+)/g, '$1');
  result = fixStuckLatexCommands(result);
  result = separateStuckFunctions(result);
  return result;
}

export function stripVectorsInText(text) {
  if (!text) return text;

  return text.replace(LATEX_SEGMENT, (segment) => {
    if (segment.startsWith('$$')) {
      return `$$${stripVectorLatex(segment.slice(2, -2))}$$`;
    }
    return `$${stripVectorLatex(segment.slice(1, -1))}$`;
  });
}

/** Длинные/сложные формулы лучше показывать блоком, иначе обрезаются в карточке. */
export function shouldRenderAsDisplayMath(latex) {
  const body = (latex || '').trim();
  if (!body) return false;
  if (body.length >= 56) return true;
  if (/\\begin\{cases\}/.test(body)) return true;
  if (/\\dfrac/.test(body)) return true;
  if (/\\left[\(\[]/.test(body) && body.length >= 36) return true;
  return false;
}

/** @deprecated используйте stripVectorsInText */
export const normalizeVectorLatex = stripVectorLatex;
export const normalizeVectorsInText = stripVectorsInText;

export function formatBookAnswerForDisplay(raw) {
  if (raw == null) return '';

  let text = String(raw).trim();
  if (!text) return '';

  text = text.replace(/<[^>]+>/g, '');
  text = text.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  text = text.replace(/^\d+\)\s*(?=(?:[абв]\)|\$|\\))/i, '');
  text = text.replace(/^\d+\.\s*(?=(?:[абв]\)|\$|\\))/i, '');

  if (!/\$[^$]+\$/.test(text) && /\\(?:frac|sqrt|log|arccos|dfrac|left)/.test(text)) {
    const subpart = text.match(/^([абв]\)\s*)/i);
    const prefix = subpart ? subpart[1] : '';
    const body = text.slice(prefix.length).trim();
    if (body) {
      text = `${prefix}$${stripVectorLatex(body)}$`;
    }
  } else {
    text = stripVectorsInText(text);
  }

  return text.trim();
}
