const byId = id => document.getElementById(id);
const titles = {
  search: "Query Lab", documents: "Documents", index: "Positional Index",
  tf: "Term Frequency", weighted: "Weighted TF", df: "DF & IDF",
  tfidf: "TF–IDF", lengths: "Vector Lengths", normalized: "Normalized TF–IDF",
};
const operators = {and: "AND", or: "OR", and_not: "AND NOT"};
const fileTypes = /\.(txt|md|csv|tsv|json|html?|pdf|docx)$/i;
let dataset;
let view = "search";
let queryBusy = false;
let loading = false;

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function notice(id, message = "") {
  byId(id).textContent = message;
  byId(id).hidden = !message;
}

async function request(url, body) {
  const options = body === undefined ? {} : {method: "POST", body};
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The request failed.");
  return result;
}

const number = value => value === 0 ? "0" : value.toFixed(4);

function table(headers, rows, className = "") {
  const node = element("table", undefined, className);
  const head = node.createTHead().insertRow();
  for (const header of headers) {
    const cell = element("th", header);
    cell.scope = "col";
    head.append(cell);
  }
  const body = node.createTBody();
  const fragment = document.createDocumentFragment();
  for (const row of rows) {
    const tr = element("tr");
    for (const [index, value] of row.entries()) {
      tr.append(element("td", value, headers[index] === "Similarity" ? "score" : ""));
    }
    fragment.append(tr);
  }
  body.append(fragment);
  return node;
}

function panel(target, title, summary, content) {
  const header = element("div", undefined, "panel-head");
  header.append(element("h2", title), element("span", summary));
  const scroll = element("div", undefined, "table-scroll");
  scroll.append(content);
  byId(target).replaceChildren(header, scroll);
}

function renderData() {
  if (!dataset || view === "search") return;
  const {documents, terms, index, df, idf} = dataset;
  let headers;
  let rows;
  if (view === "documents") {
    headers = ["Document", "File", "Words"];
    rows = documents.map(doc => [doc.id, doc.name, doc.words]);
  } else if (view === "lengths") {
    headers = ["Document", "File", "L2 vector length"];
    rows = documents.map(doc => [doc.id, doc.name, number(doc.length)]);
  } else if (view === "index") {
    headers = ["Term", "Document IDs and 1-based positions"];
    rows = terms.map(term => [
      term,
      documents.filter(doc => index[term][doc.id])
        .map(doc => doc.id + ": " + index[term][doc.id].join(", ")).join(" · "),
    ]);
  } else if (view === "df") {
    headers = ["Term", "DF", "IDF"];
    rows = terms.map(term => [term, df[term], number(idf[term])]);
  } else {
    headers = ["Term", ...documents.map(doc => doc.id)];
    rows = terms.map((term, i) => [term, ...dataset[view][i].map(view === "tf" ? String : number)]);
  }
  const filter = byId("filter").value.trim().toLowerCase();
  if (filter) {
    rows = rows.filter(row =>
      String(row[0]).toLowerCase().includes(filter) ||
      (["documents", "lengths"].includes(view) && row[1].toLowerCase().includes(filter))
    );
  }
  const matrix = ["tf", "weighted", "tfidf", "normalized"].includes(view);
  byId("data-table").replaceChildren(rows.length
    ? table(headers, rows, matrix ? "matrix" : "")
    : element("p", "No matching rows.", "empty"));
}

function showView(next) {
  view = next;
  byId("view-title").textContent = titles[view];
  byId("table-title").textContent = titles[view];
  byId("search").hidden = view !== "search";
  byId("data-view").hidden = view === "search";
  byId("filter").value = "";
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  renderData();
}

function setDataset(value) {
  dataset = value;
  byId("source").textContent = value.source.replace(/^2\.\s*/, "");
  byId("counts").textContent = value.documents.length + " documents · " + value.terms.length + " terms";
  byId("weights").hidden = true;
  panel("results", "Results", "", element("p", "Run a query to see matching documents.", "empty"));
  byId("run-query").disabled = queryBusy || loading;
  notice("message");
  renderData();
}

function showQueryField(field, input, visible) {
  byId(field).hidden = !visible;
  byId(input).disabled = !visible;
  byId(input).required = visible;
}

function updateQueryType() {
  const type = byId("query-type").value;
  const advanced = type === "advanced";
  showQueryField("expression-field", "expression", advanced);
  showQueryField("first-field", "first-phrase", !advanced);
  showQueryField("second-field", "second-phrase", Boolean(operators[type]));
  byId("query-tools").hidden = !advanced;
  byId("first-label").textContent = type === "not" ? "Excluded phrase" : type === "phrase" ? "Exact phrase" : "First phrase";
  byId("second-label").textContent = type === "and_not" ? "Excluded phrase" : "Second phrase";
  notice("message");
}

function queryExpression() {
  const type = byId("query-type").value;
  if (type === "advanced") return byId("expression").value.trim();

  const phrase = id => {
    const text = byId(id).value.trim();
    if (!text || text.includes('"')) {
      throw new Error("Enter a phrase without double quotes in each field.");
    }
    return '"' + text + '"';
  };
  const first = phrase("first-phrase");
  if (type === "phrase") return first;
  if (type === "not") return "NOT " + first;
  return first + " " + operators[type] + " " + phrase("second-phrase");
}

async function runQuery(event) {
  event.preventDefault();
  if (!dataset || queryBusy || loading) return;
  const revision = dataset.revision;
  queryBusy = true;
  byId("run-query").disabled = true;
  notice("message");
  try {
    const expression = queryExpression();
    const response = await request("/api/search", JSON.stringify({expression, revision}));
    if (revision !== dataset.revision) return;
    const headers = ["Rank", "Document", "File", "Matched terms and positions", "Similarity"];
    const rows = response.results.map((row, i) => [
      i + 1, row.id, row.name,
      row.matches.map(match => match.phrase + ": " + match.positions.join(", ")).join(" · ") || "—",
      row.score.toFixed(4),
    ]);
    panel("results", expression, rows.length + (rows.length === 1 ? " match" : " matches"), rows.length
      ? table(headers, rows)
      : element("p", "No documents match this query.", "empty"));
    panel("weights", "Query vector", "L2 length " + response.length.toFixed(6), response.weights.length ? table(
      ["Term", "Weighted TF", "TF–IDF", "Normalized weight"],
      response.weights.map(row => [row.term, number(row.weighted), number(row.tfidf), number(row.normalized)])
    ) : element("p", "This query only excludes matches. All similarity scores are zero.", "empty"));
    byId("weights").hidden = false;
  } catch (error) {
    notice("message", error.message);
  } finally {
    queryBusy = false;
    byId("run-query").disabled = loading;
  }
}

async function replaceDataset(url, body) {
  if (loading) return;
  loading = true;
  byId("run-query").disabled = true;
  const dialog = byId("dataset-dialog");
  const controls = [...dialog.querySelectorAll("button, input")];
  controls.forEach(control => { control.disabled = true; });
  notice("dataset-message", "Building the positional index with Spark…");
  try {
    setDataset(await request(url, body));
    dialog.close();
  } catch (error) {
    notice("dataset-message", error.message);
  } finally {
    loading = false;
    controls.forEach(control => { control.disabled = false; });
    byId("run-query").disabled = !dataset || queryBusy;
  }
}

for (const button of document.querySelectorAll("nav button")) {
  button.addEventListener("click", () => showView(button.dataset.view));
}
for (const button of document.querySelectorAll("[data-token]")) {
  button.addEventListener("click", () => {
    const input = byId("expression");
    const start = input.selectionStart;
    const end = input.selectionEnd;
    const token = button.dataset.token;
    const spaceBefore = token !== ")" && start > 0 && !/[\s(]/.test(input.value[start - 1]);
    const insertion = (spaceBefore ? " " : "") + token + (token === "(" ? "" : " ");
    input.setRangeText(insertion, start, end, "end");
    input.focus();
  });
}
byId("filter").addEventListener("input", renderData);
byId("query-type").addEventListener("change", updateQueryType);
byId("query-form").addEventListener("submit", runQuery);
byId("open-dataset").addEventListener("click", () => {
  notice("dataset-message");
  byId("dataset-dialog").showModal();
});
byId("close-dataset").addEventListener("click", () => byId("dataset-dialog").close());
byId("dataset-dialog").addEventListener("cancel", event => {
  if (loading) event.preventDefault();
});
byId("path-form").addEventListener("submit", event => {
  event.preventDefault();
  replaceDataset("/api/path", JSON.stringify({path: byId("path").value}));
});
for (const id of ["files", "folder"]) {
  byId(id).addEventListener("change", event => {
    const input = event.target;
    const form = new FormData();
    for (const file of input.files) {
      if (id === "files" || fileTypes.test(file.name)) {
        form.append("files", file, file.webkitRelativePath || file.name);
      }
    }
    input.value = "";
    if (!form.has("files")) {
      notice("dataset-message", "No supported files were selected.");
      return;
    }
    replaceDataset("/api/upload", form);
  });
}

request("/api/dataset").then(value => {
  if (dataset && dataset.revision > value.revision) return;
  setDataset(value);
}).catch(error => notice("message", error.message));
