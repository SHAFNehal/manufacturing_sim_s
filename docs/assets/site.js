"use strict";
const one = selector => document.querySelector(selector);
const primary = one("#primary");
const menu = one("#menu");
function toggleNav(open) {
  primary.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
}
menu.onclick = () => toggleNav(!primary.classList.contains("open"));
document.addEventListener("click", e => {
  if (!e.target.closest("header")) toggleNav(false);
});
const chapters = one(".chapters details");
if (chapters) {
  const narrow = matchMedia("(max-width:940px)");
  const layout = () => { chapters.open = !narrow.matches; };
  narrow.addEventListener("change", layout);
  layout();
}
const cycle = one("#cycle");
if (cycle) {
  const trials = JSON.parse(one("#trials").textContent);
  cycle.oninput = () => {
    const trial = trials[cycle.value];
    cycle.setAttribute("aria-valuetext", trial.seconds);
    for (const [id, value] of Object.entries(trial)) document.getElementById(id).textContent = value;
  };
  cycle.oninput();
}

for (const table of document.querySelectorAll("article table")) {
  if (table.closest(".course-guide") && table.tHead) {
    const headers = table.tHead.rows[0].cells;
    for (const row of table.tBodies[0].rows) {
      for (const cell of row.cells) {
        if (cell.cellIndex) cell.dataset.label = headers[cell.cellIndex].textContent;
      }
    }
  }
  const box = document.createElement("div");
  box.className = "scroll";
  table.before(box);
  box.append(table);
}
for (const file of document.querySelectorAll('article a[href$=".ipynb"], article a[href$=".py"]')) {
  file.download = "";
}
for (const code of document.querySelectorAll("pre > code")) {
  const block = document.createElement("div");
  block.className = "code";
  const pre = code.parentNode;
  pre.before(block);
  const button = document.createElement("button");
  button.textContent = "Copy";
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      button.textContent = "Selected";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 1600);
  };
  block.append(button,pre);
}

const finder = one("#finder");
const input = finder.querySelector("input");
const matches = one("#matches");
function search() {
  matches.replaceChildren();
  const words = input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  if (!words.length) {
    matches.textContent = "Try “batch”, “Plant.run” or “AGV”.";
    return;
  }
  const hits = [];
  for (const entry of window.guideIndex || []) {
    const title = entry.title.toLowerCase();
    const body = entry.text.toLowerCase();
    if (!words.every(w => title.includes(w) || body.includes(w))) continue;
    const score = words.reduce((v,w) => v + (title.split("(")[0] === w ? 9 : title.startsWith(w) ? 5 : title.includes(w) ? 3 : 0),0);
    hits.push({entry,score});
  }
  hits.sort((a,b) => b.score-a.score || a.entry.text.length-b.entry.text.length);
  for (const {entry} of hits.slice(0,20)) {
    const a = document.createElement("a");
    a.href = new URL(entry.location, new URL(document.body.dataset.home, document.baseURI));
    a.textContent = entry.title.split("(")[0].replace("¶","").trim();
    const description = document.createElement("small");
    description.textContent = entry.text.slice(0,150);
    a.append(description);
    a.onclick = () => finder.close();
    matches.append(a);
  }
  if (!hits.length) matches.textContent = "No matches. Try fewer words.";
}
input.oninput = search;
input.onkeydown = e => {
  if (e.key === "Enter" && matches.querySelector("a")) {
    e.preventDefault();
    matches.querySelector("a").click();
  }
};
function openSearch() {
  toggleNav(false);
  finder.showModal();
  input.select();
  if (window.guideIndex) return search();
  matches.textContent = "Loading search…";
  const script = document.createElement("script");
  script.src = document.body.dataset.index;
  script.onload = search;
  script.onerror = () => { matches.textContent = "Search could not load. Browse the page links instead."; };
  document.head.append(script);
}
one("#search").onclick = openSearch;
document.addEventListener("keydown", e => {
  if (e.key === "Escape") toggleNav(false);
  if (e.key === "/" && !finder.open && !e.metaKey && !e.ctrlKey && !e.altKey) {
    e.preventDefault();
    openSearch();
  }
});
