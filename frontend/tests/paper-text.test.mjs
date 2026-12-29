import test from "node:test";
import assert from "node:assert/strict";
import { citedSources, normalizeMathDelimiters as normalize, sanitizeReaderText as sanitize } from "../src/lib/paper-text.ts";

test("normalizes inline, display and double-escaped delimiters", () => {
  assert.equal(normalize(String.raw`\(x^2\) and \\(\beta\\)`), String.raw`$x^2$ and $\beta$`);
  assert.equal(normalize(String.raw`\[a=b\]`).trim(), "$$\na=b\n$$");
  assert.equal(normalize("$x$"), "$x$");
});

test("leaves inline code, fenced code and unfinished streaming fences intact", () => {
  const math = String.raw`\(x\)`;
  for (const code of ["`" + math + "`", "`` a ` " + math + " ``",
                      "```js\n" + math + "\n```", "~~~\n" + math + "\n~~~"]) {
    assert.equal(normalize(code + "\n" + math), code + "\n$x$");
  }
  assert.equal(normalize("```\n" + math), "```\n" + math);
});

test("cleans extracted TeX while preserving prose, author names and equations", () => {
  assert.equal(sanitize(String.raw`\colorred Result [scale=0.6]Figures/ModalNet-21`).trim(), "Result");
  assert.equal(sanitize(String.raw`\authorYueen Ma`), "Yueen Ma");
  assert.equal(sanitize(String.raw`\scalebox0.75 \tikzset`).trim(), "");
  assert.equal(sanitize(String.raw`Keep $\color{red}x^2$ here.`), String.raw`Keep $\color{red}x^2$ here.`);
});

test("omits uncited chips and accepts versioned citations", () => {
  const sources = ["https://arxiv.org/pdf/1706.03762", "https://arxiv.org/pdf/2405.14093v8"];
  assert.deepEqual(citedSources("See arXiv:1706.03762v7.", sources), sources.slice(0, 1));
  assert.deepEqual(citedSources("No excerpts for arXiv:2699.99999.", sources), []);
});
