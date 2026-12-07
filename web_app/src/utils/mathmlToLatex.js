const OPERATOR_MAP = {
  '×': '\\times',
  '·': '\\cdot',
  '⋅': '\\cdot',
  '−': '-',
  '–': '-',
  '—': '-',
  '→': '\\rightarrow',
  '↔': '\\leftrightarrow',
  '≤': '\\leq',
  '≥': '\\geq',
  '≠': '\\neq',
  '±': '\\pm',
  '∞': '\\infty',
  '°': '^{\\circ}',
  '∠': '\\angle',
  'π': '\\pi',
  'α': '\\alpha',
  'β': '\\beta',
  'γ': '\\gamma',
  'δ': '\\delta',
  'θ': '\\theta',
  'λ': '\\lambda',
  'μ': '\\mu',
  'ρ': '\\rho',
  'φ': '\\varphi',
  'ω': '\\omega',
  'Δ': '\\Delta',
  'Σ': '\\Sigma',
};

const FUNCTION_NAMES = new Set([
  'sin',
  'cos',
  'tan',
  'cot',
  'sec',
  'csc',
  'log',
  'ln',
  'lg',
  'arcsin',
  'arccos',
  'arctan',
  'arcctg',
  'ctg',
  'tg',
]);

function localTagName(element) {
  return (element.localName || element.tagName || '').toLowerCase().replace(/^.*:/, '');
}

function nodeText(element) {
  return (element.textContent || '').trim();
}

function mapOperator(value) {
  const trimmed = (value || '').trim();
  if (!trimmed) return '';
  if (OPERATOR_MAP[trimmed] !== undefined) {
    return OPERATOR_MAP[trimmed];
  }
  return trimmed;
}

function childElements(element) {
  return Array.from(element.children || []);
}

function childLatex(element) {
  return childElements(element).map(convertMathmlNode).join('');
}

function stripOuterBraces(value) {
  const trimmed = (value || '').trim();
  if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

function wrapIfNeeded(value) {
  const trimmed = (value || '').trim();
  if (!trimmed) return '{}';
  if (
    trimmed.includes('\\frac')
    || trimmed.includes('\\sqrt')
    || trimmed.includes('^{')
    || trimmed.includes('_{')
    || trimmed.startsWith('(')
    || trimmed.startsWith('{')
  ) {
    return `{${trimmed}}`;
  }
  return trimmed;
}

function isAccentArrow(element) {
  return localTagName(element) === 'mover'
    && (element.getAttribute('accent') === 'true' || element.getAttribute('accent') === '1');
}

function convertMathmlNode(element) {
  if (!element) return '';

  const tag = localTagName(element);

  switch (tag) {
    case 'math':
    case 'mstyle':
    case 'semantics':
    case 'mrow':
      return childElements(element)
        .filter((child) => localTagName(child) !== 'annotation')
        .map(convertMathmlNode)
        .join('');

    case 'mi': {
      const value = nodeText(element);
      if (!value) return '';
      if (FUNCTION_NAMES.has(value)) {
        // Trailing space so `\ln` + `x` becomes `\ln x`, not unknown `\lnx`.
        return `\\${value} `;
      }
      return value;
    }

    case 'mn': {
      const value = nodeText(element).replace(/\s+/g, '');
      return value.replace(/,/g, '{,}');
    }

    case 'mo':
      return mapOperator(nodeText(element));

    case 'mtext':
      return `\\text{${nodeText(element)}}`;

    case 'msup': {
      const children = childElements(element);
      if (children.length < 2) return childLatex(element);
      const base = convertMathmlNode(children[0]);
      const exp = convertMathmlNode(children[1]);
      return `${wrapIfNeeded(base)}^{${exp}}`;
    }

    case 'msub': {
      const children = childElements(element);
      if (children.length < 2) return childLatex(element);
      const base = convertMathmlNode(children[0]);
      const sub = convertMathmlNode(children[1]);
      const baseText = nodeText(children[0]).toLowerCase();
      if (baseText === 'log' || baseText === 'ln' || baseText === 'lg') {
        return `${base}_{${sub}} `;
      }
      return `${wrapIfNeeded(base)}_{${sub}}`;
    }

    case 'msubsup': {
      const children = childElements(element);
      if (children.length < 3) return childLatex(element);
      const base = convertMathmlNode(children[0]);
      const sub = convertMathmlNode(children[1]);
      const sup = convertMathmlNode(children[2]);
      return `${wrapIfNeeded(base)}_{${sub}}^{${sup}}`;
    }

    case 'mfrac': {
      const children = childElements(element);
      if (children.length < 2) return childLatex(element);
      return `\\frac{${convertMathmlNode(children[0])}}{${convertMathmlNode(children[1])}}`;
    }

    case 'msqrt': {
      const body = childLatex(element);
      return body ? `\\sqrt{${body}}` : '\\sqrt{}';
    }

    case 'mroot': {
      const children = childElements(element);
      if (children.length < 2) return childLatex(element);
      return `\\sqrt[${convertMathmlNode(children[1])}]{${convertMathmlNode(children[0])}}`;
    }

    case 'mover': {
      const children = childElements(element);
      if (children.length < 2) return childLatex(element);
      if (isAccentArrow(element)) {
        return stripOuterBraces(convertMathmlNode(children[0]));
      }
      const base = convertMathmlNode(children[0]);
      const over = convertMathmlNode(children[1]);
      return `\\overset{${over}}{${stripOuterBraces(base)}}`;
    }

    case 'munderover':
    case 'munder':
    case 'mtable':
    case 'mtr':
    case 'mtd':
      return childLatex(element);

    default:
      return childLatex(element) || nodeText(element);
  }
}

export function isMathElement(element) {
  return localTagName(element) === 'math';
}

export function mathmlElementToLatex(element) {
  if (!element) return '';
  return convertMathmlNode(element).replace(/\s+/g, ' ').trim();
}

export function htmlSupSubToLatex(element) {
  const tag = (element.tagName || '').toLowerCase();
  const child = element.textContent || '';
  if (tag === 'sup') {
    return `^{${child.trim()}}`;
  }
  if (tag === 'sub') {
    return `_{${child.trim()}}`;
  }
  return child;
}
