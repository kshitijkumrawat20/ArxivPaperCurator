// Keep Markdown fences and exact-length inline code spans opaque to text cleanup.
function outsideCode(text: string, transform: (prose: string) => string): string {
  const tokens = /^ {0,3}(~{3,}|`{3,})[^\n]*|`+/gm;
  let result = "", start = 0;
  for (let token; (token = tokens.exec(text)); ) {
    let end = tokens.lastIndex;
    if (token[1]) {
      const fence = token[1];
      const closing = new RegExp("^ {0,3}" + fence[0] + "{" + fence.length + ",}[ \\t]*\\r?$", "gm");
      closing.lastIndex = end;
      end = closing.exec(text) ? closing.lastIndex : text.length;
    } else {
      const closing = new RegExp("(?<!`)`{" + token[0].length + "}(?!`)", "g");
      closing.lastIndex = end;
      if (!closing.exec(text)) continue;
      end = closing.lastIndex;
    }
    result += transform(text.slice(start, token.index)) + text.slice(token.index, end);
    start = end;
    tokens.lastIndex = end;
  }
  return result + transform(text.slice(start));
}

export function normalizeMathDelimiters(text: string): string {
  if (!/\\[[(]/.test(text)) return text;
  return outsideCode(text, prose => prose
    .replace(/\\{1,2}\[([\s\S]*?)\\{1,2}\]/g, (_, math: string) => "\n\n$$\n" + math.trim() + "\n$$\n\n")
    .replace(/\\{1,2}\(([\s\S]*?)\\{1,2}\)/g, (_, math: string) => "$" + math.trim() + "$"));
}

export function sanitizeReaderText(text: string): string {
  if (!text.includes("\\") && !text.includes("[scale")) return text;
  return outsideCode(text, prose => prose.replace(
    /\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\\begin\{(equation\*?|align\*?|gather\*?|math|displaymath)\}[\s\S]*?\\end\{\1\}|\\color(?:\{[^{}\n]*\}|red\b|blue\b)|\\scalebox(?:\{[\d.]+\}|[\d.]+)|\\tikzset\b(?:\{(?:[^{}]|\{[^{}]*\})*\})?|\\includegraphics(?:\[[^\]\n]*\])?\{[^{}\n]*\}|\[scale\s*=[^\]\n]+\](?:Figures|figures)\/[\w./-]+|\\author(?=[A-Z{])/g,
    value => /^(\$|\\[[(]|\\begin\{)/.test(value) ? value : "",
  ));
}


// Defensively match the final answer against retrieved links from older API responses too.
export function citedSources(answer: string, sources: string[]): string[] {
  const pattern = /(?<![\w.])(\d{4}\.\d{4,5}|[a-z][a-z.-]+\/\d{7})(v\d+)?(?!\w)/gi;
  const ids = Array.from(answer.matchAll(pattern));
  return [...new Set(sources)].filter(source => {
    const [candidate] = source.matchAll(pattern);
    return candidate && ids.some(id => id[1] === candidate[1] && (!id[2] || !candidate[2] || id[2] === candidate[2]));
  });
}
