// Facts: the same rows on every thread (Next, Waiting on, Due, Money, Who, Decided, Link), set with
// `concierge facts "Key=value" ...`. Rows a job set under any other key are other_facts, shown in History.

function factRows(facts) {
  return Object.entries(facts || {}).map(([k, v]) => `<div><b>${esc(k)}</b><span>${linkify(v)}</span></div>`).join("");
}

function factsCard(facts) {
  const rows = factRows(facts);
  return rows ? `<div class="facts">${rows}</div>` : "";
}
