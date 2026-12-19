// Utilitaires DOM : le contenu du fichier n'est jamais interprété comme du HTML.
import { icons } from "./icon-data.js";

export const $ = (id) => document.getElementById(id);

export function node(tag, className = "", content = "") {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = content;
  return element;
}

export function icon(name) {
  const element = node("i");
  element.dataset.lucide = name;
  return element;
}

export function renderIcons() {
  const ns = "http://www.w3.org/2000/svg";
  document.querySelectorAll("i[data-lucide]").forEach(element => {
    const definition = icons[element.dataset.lucide];
    if (!definition) return;
    const svg = document.createElementNS(ns, "svg");
    for (const [key, value] of Object.entries({
      viewBox: "0 0 24 24", width: "20", height: "20", fill: "none",
      stroke: "currentColor", "stroke-width": "1.7",
      "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true"
    })) svg.setAttribute(key, value);
    for (const [tag, attributes] of definition) {
      const shape = document.createElementNS(ns, tag);
      for (const [key, value] of Object.entries(attributes)) shape.setAttribute(key, value);
      svg.append(shape);
    }
    element.replaceWith(svg);
  });
}

export function number(value, unit = "") {
  if (value === null || value === undefined || !Number.isFinite(value)) return "Non calculable";
  const options = value !== 0 && Math.abs(value) < 0.01
    ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 2 };
  return new Intl.NumberFormat("fr-FR", options).format(value)
    + (unit ? " " + unit : "");
}

export function set(id, value) {
  $(id).textContent = value;
}
