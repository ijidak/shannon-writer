// The guide links and explanations also work without scripting.
const toolbar = document.querySelector(".toolbar");
if (toolbar) {
  const search = toolbar.querySelector("input");
  const filters = toolbar.querySelectorAll("[data-filter]");
  const cards = document.querySelectorAll(".card");
  const empty = document.querySelector("#empty");
  function update() {
    const group = toolbar.querySelector('[aria-pressed="true"]').dataset.filter;
    const terms = search.value.trim().toLowerCase().split(/\s+/);
    let count = 0;
    for (const card of cards) {
      const text = (card.textContent + " " + card.dataset.terms).toLowerCase();
      card.hidden = (group !== "all" && card.dataset.group !== group)
        || !terms.every(term => text.includes(term));
      if (!card.hidden) count++;
    }
    document.querySelector('[role="status"]').textContent = count === 1 ? "1 guide" : count + " guides";
    empty.hidden = count > 0;
  }
  for (const button of filters) {
    button.onclick = () => {
      for (const other of filters) other.setAttribute("aria-pressed", other === button);
      update();
    };
  }
  search.oninput = update;
  empty.querySelector("button").onclick = () => {
    search.value = "";
    filters[0].click();
    search.focus();
  };
  document.addEventListener("keydown", event => {
    if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey && event.target !== search) {
      event.preventDefault();
      search.focus();
    }
  });
  toolbar.hidden = false;
  update();
}

// Turn a sequence of examples into a switchable diagram when scripting is available.
for (const figure of document.querySelectorAll("[data-examples]")) {
  const panels = [...figure.querySelectorAll(".panel")];
  const controls = document.createElement("div");
  controls.className = "switch";
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", figure.dataset.examples);
  const select = active => {
    panels.forEach((panel, i) => {
      panel.hidden = i !== active;
      controls.children[i].setAttribute("aria-pressed", i === active);
    });
  };
  panels.forEach((panel, i) => {
    const button = document.createElement("button");
    button.textContent = panel.querySelector("h3").textContent;
    button.onclick = () => select(i);
    controls.append(button);
  });
  panels[0].before(controls);
  figure.classList.add("interactive");
  select(0);
}

const layers = document.querySelector(".layers");
if (layers) {
  const inputs = [...layers.querySelectorAll("input")];
  const result = layers.querySelector("output");
  function resolveSetting() {
    const active = inputs.find(input => input.checked);
    for (const input of inputs) input.parentElement.classList.toggle("mint", input === active);
    result.querySelector("span").textContent = active.parentElement.querySelector("span").firstChild.textContent;
    result.querySelector("strong").textContent = active.parentElement.querySelector("b").textContent;
  }
  document.querySelector("#try-layers").hidden = false;
  for (const input of inputs.slice(0, -1)) {
    input.disabled = false;
    input.onchange = resolveSetting;
  }
  resolveSetting();
}

const margin = document.querySelector("#margin");
if (margin) {
  const order = document.querySelector("#order");
  const bake = order.querySelector(".mint");
  const cool = order.querySelector(".peach");
  function replay() {
    const move = margin.valueAsNumber < 0.1;
    document.querySelector(".meter output").textContent = margin.valueAsNumber.toFixed(1);
    order.querySelector("small").textContent = move ? "Move · cost 1.7" : "Keep · cost 1.8";
    order.append(move ? bake : cool);
  }
  margin.disabled = false;
  margin.oninput = replay;
  replay();
}
