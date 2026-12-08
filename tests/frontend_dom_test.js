/* Executes the real app.js against a small DOM stub and renders a quote. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

function makeElement(id) {
  return {
    id: id,
    value: "",
    innerHTML: "",
    textContent: "",
    className: "",
    files: [],
    disabled: false,
    handlers: {},
    classList: {
      add: function () {},
      remove: function () {}
    },
    addEventListener: function (type, handler) {
      this.handlers[type] = handler;
    },
    appendChild: function () {},
    removeChild: function () {},
    click: function () {}
  };
}

const elements = {};
const document = {
  getElementById: function (id) {
    if (!elements[id]) elements[id] = makeElement(id);
    return elements[id];
  },
  querySelectorAll: function () {
    return [];
  },
  createElement: function (tag) {
    return makeElement(tag);
  },
  body: { appendChild: function () {}, removeChild: function () {} }
};

const quote = JSON.parse(fs.readFileSync(path.join(__dirname, "fixture_quote.json"), "utf8"));

const fetchMock = function (url) {
  const body = url.indexOf("/api/profiles") >= 0
    ? [{ key: "general", label: "General quote", weights: {} }]
    : url.indexOf("/api/samples") >= 0
      ? [{ id: "bracket_batch", title: "Clean L bracket batch", summary: "control" }]
      : quote;
  return Promise.resolve({
    json: function () { return Promise.resolve(body); },
    text: function () { return Promise.resolve(JSON.stringify(body)); }
  });
};

const context = {
  document: document,
  fetch: fetchMock,
  console: console,
  Blob: function () {},
  URL: { createObjectURL: function () { return "blob:"; } },
  Promise: Promise,
  Object: Object,
  Array: Array,
  String: String,
  Number: Number,
  Math: Math,
  JSON: JSON,
  setTimeout: setTimeout
};
context.window = context;
context.globalThis = context;

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
vm.createContext(context);
vm.runInContext(source, context, { filename: "app.js" });

const brief = document.getElementById("brief");
brief.value = "[Meta]\nJob name | DOM test\nQuantity | 2\n";

document.getElementById("quoteBtn").handlers.click();

setTimeout(function () {
  const html = document.getElementById("results").innerHTML;
  const status = document.getElementById("status").textContent;
  if (!html || html.indexOf("scorecard") < 0) {
    console.error("FAIL: the results panel was not rendered");
    process.exit(1);
  }
  if (html.indexOf("Unit price") < 0) {
    console.error("FAIL: the quote summary is missing");
    process.exit(1);
  }
  if (status.indexOf("Quote ready") < 0) {
    console.error("FAIL: the status line was not set: " + status);
    process.exit(1);
  }
  console.log("OK: the front end rendered a quote (" + status + ")");
}, 50);
