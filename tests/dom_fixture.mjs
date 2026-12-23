// DOM de test minimal pour exécuter le vrai JavaScript, sans rendu graphique.
// Les requêtes fetch sont réelles; les éléments et événements sont simulés.
import { execFileSync } from "node:child_process";

export class Element {
  constructor(tag, attrs = {}, children = []) {
    this.tagName = tag;
    this.attrs = { ...attrs };
    this.id = attrs.id || "";
    this.className = attrs.class || "";
    this.hidden = Object.hasOwn(attrs, "hidden");
    this.disabled = false;
    this.dataset = {};
    for (const [name, value] of Object.entries(attrs)) {
      if (name.startsWith("data-")) this.dataset[name.slice(5)] = value;
    }
    this.style = { setProperty(key, value) { this[key] = value; } };
    this.classList = {
      toggle: (name, force) => {
        const items = new Set(this.className.split(/\s+/).filter(Boolean));
        if (force) items.add(name); else items.delete(name);
        this.className = [...items].join(" ");
      }
    };
    this.children = [];
    this._value = attrs.value;
    this.append(...children);
  }
  get value() {
    if (this.tagName === "select") return this._value ?? this.children[0]?.value ?? "";
    return this._value ?? "";
  }
  set value(v) { this._value = v; }
  get textContent() { return this.children.map(x => typeof x === "string" ? x : x.textContent).join(""); }
  set textContent(value) { this.children = [String(value ?? "")]; }
  get childElementCount() { return this.children.filter(x => x instanceof Element).length; }
  append(...children) {
    for (const child of children) {
      if (child instanceof Element) {
        if (child.parent) child.parent.children = child.parent.children.filter(item => item !== child);
        child.parent = this;
      }
      this.children.push(child);
    }
  }
  prepend(...children) {
    for (const child of children) if (child instanceof Element) child.parent = this;
    this.children.unshift(...children);
  }
  replaceChildren(...children) { this.children = []; this._value = undefined; this.append(...children); }
  setAttribute(key,value) { this.attrs[key] = value; }
  removeAttribute(key) { delete this.attrs[key]; }
  replaceWith(replacement) {
    if (!this.parent) throw Error("Élément détaché");
    const i = this.parent.children.indexOf(this);
    this.parent.children[i] = replacement;
    replacement.parent = this.parent;
  }
  focus() {}
  click() { return this.onclick?.({target:this}); }
  querySelectorAll(selector) {
    const out = [];
    function matches(el) {
      if (selector === ".v3-tabs button") return el.tagName === "button" && el.parent?.className.split(" ").includes("v3-tabs");
      if (selector === "i[data-lucide]") return el.tagName === "i" && "lucide" in el.dataset;
      if (selector === "[data-tab]") return "tab" in el.dataset;
      if (selector === "[data-panel]") return "panel" in el.dataset;
      return el.tagName === selector;
    }
    function visit(el) {
      for (const child of el.children) {
        if (child instanceof Element) {
          if (matches(child)) out.push(child);
          visit(child);
        }
      }
    }
    visit(this);
    return out;
  }
}

export function installerDOM() {
  const raw = JSON.parse(execFileSync(process.env.PYTHON || "python",["tests/html_fixture.py"],{encoding:"utf8"}));
  function construire(item) {
    if (typeof item === "string") return item;
    return new Element(item.tag,item.attrs,item.children.map(construire));
  }
  const root = construire(raw);
  function rechercher(el,id) {
    if (el.id === id) return el;
    for (const child of el.children) {
      if (child instanceof Element) {
        const found = rechercher(child,id);
        if (found) return found;
      }
    }
    return null;
  }
  globalThis.document = {
    getElementById:id => rechercher(root,id),
    createElement:tag => new Element(tag),
    createElementNS:(_ns,tag) => new Element(tag),
    querySelectorAll:selector => root.querySelectorAll(selector)
  };
  globalThis.Option = function(label,value) {
    const element = new Element("option",{value});
    element.textContent = label;
    return element;
  };
  globalThis.window = {scrollTo(){},addEventListener(){},confirm(){return true;},location:{href:""},print(){this.printed=true;}};
  globalThis.requestAnimationFrame = callback => callback();
  return id => document.getElementById(id);
}
