"use strict";

const list = $("results");
const libraryStatus = $("resultsLabel");
let view = "search";
let catalog = new Map();
let query = "";
let offset = 0;
let loading = false;
let generation = 0;
let more = false;
let matches = [{
  id: "bVBvn7Ql9NY", title: "Scriabin · Étude in D♯ minor, Op. 8 No. 12",
  by: "Vladimir Horowitz · 1962", seconds: 130
}];

function mark(button, saved) {
  button.textContent = saved ? "★" : "☆";
  button.setAttribute("aria-pressed", String(Boolean(saved)));
  button.title = saved ? "Remove bookmark" : "Bookmark video";
}

async function library(action, item) {
  const request = action && {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action, item})
  };
  const response = await fetch("/library", request);
  if (!response.ok) throw Error();
  catalog = new Map((await response.json()).map(entry => [entry.id, entry]));
  if (selected) mark($("bookmark"), catalog.get(selected.id)?.saved);
}

// Serialize visits and edits so a late reply cannot undo a new bookmark.
let pending = Promise.resolve();
function updateLibrary(action, item) {
  pending = pending.then(() => library(action, item)).then(() => {
    if (action !== "visit" || view !== "search") renderLibrary();
  }).catch(() => { libraryStatus.textContent = "Could not update the library."; });
}
updateLibrary();

$("bookmark").onclick = () => {
  updateLibrary("bookmark", {...selected, saved: !catalog.get(selected.id)?.saved});
};

function addResult(item) {
  const row = document.createElement("div");
  row.className = "result";
  const button = document.createElement("button");
  const thumb = new Image();
  thumb.src = "https://i.ytimg.com/vi/" + item.id + "/mqdefault.jpg";
  thumb.alt = "";
  thumb.loading = "lazy";
  thumb.referrerPolicy = "no-referrer";
  const text = document.createElement("span");
  text.textContent = item.title;
  const caption = document.createElement("small");
  caption.textContent = [item.by, item.seconds && clock(item.seconds)].filter(Boolean).join(" · ");
  text.append(caption);
  button.append(thumb, text);
  if (selected?.id === item.id) button.setAttribute("aria-current", "true");
  button.onclick = () => {
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    button.setAttribute("aria-current", "true");
    const previous = catalog.get(item.id);
    const local = view !== "search" && previous?.stored;
    mark($("bookmark"), previous?.saved);
    $("bookmark").disabled = false;
    select({...item, stored: local});
    updateLibrary("visit", item);
  };
  row.append(button);
  if (view === "history" || view === "saved") {
    const remove = document.createElement("button");
    remove.className = "remove";
    remove.textContent = "×";
    const history = view === "history";
    remove.title = history ? "Remove from history" : "Remove bookmark";
    remove.setAttribute("aria-label", remove.title + " · " + item.title);
    remove.onclick = () => updateLibrary(history ? "forget" : "bookmark", {...item, saved: false});
    row.append(remove);
  }
  list.append(row);
}

const nextPage = document.createElement("button");
nextPage.id = "more";
nextPage.textContent = "More results";
nextPage.onclick = loadMore;
const observer = new IntersectionObserver(entries => {
  if (entries.some(entry => entry.isIntersecting)) loadMore();
}, {root: list, rootMargin: "0px 0px 160px"});

function renderLibrary() {
  const scroll = list.scrollTop;
  const focused = [...list.querySelectorAll("button")].indexOf(document.activeElement);
  observer.disconnect();
  list.replaceChildren();
  const search = view === "search";
  const items = search ? matches : [...catalog.values()]
    .filter(item => view === "history" ? item.seen : item.saved)
    .sort((a, b) => (b.seen || 0) - (a.seen || 0));
  items.forEach(addResult);
  libraryStatus.textContent = items.length ? "" : search ?
    (loading ? "Searching YouTube…" : "No results.") :
    view === "history" ? "No performances in history." : "Use the star beside a title to bookmark it.";
  if (search && more) {
    list.append(nextPage);
    if (!loading) observer.observe(nextPage);
  }
  if (focused >= 0) {
    const buttons = list.querySelectorAll("button");
    const replacement = buttons[Math.min(focused, buttons.length - 1)];
    (replacement || $("views").querySelector("[aria-pressed=true]")).focus({preventScroll:true});
  }
  list.scrollTop = scroll;
}

function changeView(name) {
  view = name;
  for (const button of $("views").children) {
    button.setAttribute("aria-pressed", String(button.value === name));
  }
  list.scrollTop = 0;
  renderLibrary();
}
for (const button of $("views").children) button.onclick = () => changeView(button.value);

async function loadMore() {
  if (loading || !more || view !== "search") return;
  const current = generation;
  loading = true;
  observer.disconnect();
  libraryStatus.textContent = "";
  nextPage.disabled = true;
  nextPage.textContent = "Searching…";
  try {
    const response = await fetch("/search?" + new URLSearchParams({q:query, offset}));
    if (!response.ok) throw Error();
    const page = await response.json();
    if (current !== generation) return;
    const ids = new Set(matches.map(item => item.id));
    const previous = matches.length;
    for (const item of page.items) {
      if (!ids.has(item.id)) matches.push(item);
      ids.add(item.id);
    }
    offset = page.next;
    more = offset !== null && previous < matches.length;
    loading = false;
    nextPage.disabled = false;
    nextPage.textContent = "More results";
    if (view === "search") {
      nextPage.remove();
      matches.slice(previous).forEach(addResult);
      if (!matches.length) libraryStatus.textContent = "No results. Try a different title.";
      if (more) {
        list.append(nextPage);
        observer.observe(nextPage);
      }
    }
  } catch {
    if (current !== generation) return;
    loading = false;
    nextPage.disabled = false;
    nextPage.textContent = "Search failed · Retry";
  }
}

$("search").onsubmit = event => {
  event.preventDefault();
  generation++;
  query = $("query").value.trim();
  offset = 0;
  matches = [];
  more = true;
  loading = false;
  changeView("search");
  loadMore();
};
renderLibrary();
