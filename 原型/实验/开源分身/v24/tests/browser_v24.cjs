// Exercise generated offline page scripts with synthetic data and a minimal DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const pages = JSON.parse(fs.readFileSync(0, 'utf8'));
function load(html) {
  const ids = {}, downloads = [], urls = new Map();
  class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.value = ''; }
    append(n) { this.children.push(n); }
    replaceChildren() { this.children = []; }
    setAttribute(k, v) { this[k] = v; }
    click() { if (this.download) downloads.push(JSON.parse(urls.get(this.href))); }
  }
  for (const match of html.matchAll(/id="([^"]+)"/g)) ids[match[1]] = new Element('root');
  const context = vm.createContext({
    document: { createElement: tag => new Element(tag), getElementById: id => ids[id] },
    Blob: class { constructor(parts) { this.text = parts.join(''); } },
    URL: { createObjectURL(blob) { const id = 'blob:' + urls.size; urls.set(id, blob.text); return id; },
           revokeObjectURL() {} },
    setTimeout() {},
  });
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  vm.runInContext(script, context);
  return { ids, downloads };
}
function all(root, tag) {
  return root.children.flatMap(c => [...(c.tag === tag ? [c] : []), ...all(c, tag)]);
}
(async () => {
  const participant = load(pages.participant);
  const fields = all(participant.ids.questions, 'textarea');
  assert.equal(fields.length, 12);
  for (const f of fields) { f.value = 'SECRET_SELF_ANSWER'; f.oninput(); }
  const skip = all(participant.ids.questions, 'input').at(-1);
  skip.checked = true; skip.onchange();
  participant.ids.export.onclick();
  const privateFile = participant.downloads[0];
  assert.equal(privateFile.answers.length, 12);
  assert.equal(privateFile.answers[11].skipped, true);

  const review = load(pages.review);
  assert.equal(review.ids.cards.children.length, 0);
  assert.equal(review.ids.export.disabled, true);
  const input = value => ({ target: { files: [{ text: async () => JSON.stringify(value) }] } });
  await review.ids.answers.onchange(input({ ...privateFile, questions_sha256: 'wrong' }));
  assert.equal(review.ids.cards.children.length, 0);
  await review.ids.answers.onchange(input(privateFile));
  assert.equal(review.ids.cards.children.length, 0);
  review.ids.independent.checked = true;
  review.ids.independent.onchange();
  assert.equal(review.ids.cards.children.length, 12);
  assert.equal(review.ids.export.disabled, false);
  for (const select of all(review.ids.cards, 'select')) {
    if (!select.disabled) { select.value = 'yes'; select.onchange(); }
  }
  review.ids.export.onclick();
  const ratings = review.downloads[0];
  assert(!JSON.stringify(ratings).includes('SECRET_SELF_ANSWER'));
  assert.equal(ratings.ratings[1].overall, ''); // Malformed candidate has no text.
  assert.equal(ratings.ratings[11].overall, ''); // Participant skipped this question.
  assert.equal(ratings.ratings[0].overall, 'yes');
  process.stdout.write(JSON.stringify(ratings));
})().catch(error => { console.error(error); process.exitCode = 1; });
