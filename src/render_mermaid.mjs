#!/usr/bin/env node

import { readFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const nodeModulesDir = process.env.STO_MERMAID_NODE_MODULES || fileURLToPath(new URL('../node_modules/', import.meta.url));
const mermaidPath = pathToFileURL(path.join(nodeModulesDir, 'mermaid', 'dist', 'mermaid.core.mjs')).href;
const linkedomPath = pathToFileURL(path.join(nodeModulesDir, 'linkedom', 'worker.js')).href;
const svgPathPropertiesPath = pathToFileURL(path.join(nodeModulesDir, 'svg-path-properties', 'dist', 'main.mjs')).href;

function parseLength(value, fallback = 0) {
  if (value == null || value === '') {
    return fallback;
  }
  const parsed = Number.parseFloat(String(value));
  return Number.isFinite(parsed) ? parsed : fallback;
}

function readFontSize(node) {
  const fontSizeAttr = node.getAttribute?.('font-size');
  if (fontSizeAttr) {
    return parseLength(fontSizeAttr, 16);
  }

  const style = node.getAttribute?.('style') || '';
  const match = style.match(/font-size:\s*([0-9.]+)(px|pt)?/i);
  if (!match) {
    return 16;
  }

  const size = parseLength(match[1], 16);
  return match[2] === 'pt' ? size * (96 / 72) : size;
}

function estimateTextBox(node) {
  const rawText = (node.textContent || '').trim();
  const lines = rawText
    .split(/\n+/)
    .map((line) => line.replace(/\s+/g, ' ').trim())
    .filter(Boolean);
  const text = lines.length > 0 ? lines : [''];
  const fontSize = readFontSize(node);
  const longestLine = text.reduce((longest, line) => Math.max(longest, line.length), 0);
  const width = Math.max(1, longestLine) * fontSize * 0.85 + fontSize * 0.5;
  const height = Math.max(1, text.length) * fontSize * 1.35;
  return {
    x: parseLength(node.getAttribute?.('x')),
    y: parseLength(node.getAttribute?.('y')) - height,
    width,
    height,
  };
}

function unionBoxes(boxes) {
  if (!boxes.length) {
    return { x: 0, y: 0, width: 0, height: 0 };
  }

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  for (const box of boxes) {
    minX = Math.min(minX, box.x);
    minY = Math.min(minY, box.y);
    maxX = Math.max(maxX, box.x + box.width);
    maxY = Math.max(maxY, box.y + box.height);
  }

  return {
    x: minX,
    y: minY,
    width: maxX - minX,
    height: maxY - minY,
  };
}

function estimateBox(node) {
  const tag = (node.tagName || '').toLowerCase();

  if (tag === 'text' || tag === 'tspan') {
    return estimateTextBox(node);
  }

  if (tag === 'rect') {
    return {
      x: parseLength(node.getAttribute('x')),
      y: parseLength(node.getAttribute('y')),
      width: parseLength(node.getAttribute('width')),
      height: parseLength(node.getAttribute('height')),
    };
  }

  if (tag === 'circle') {
    const r = parseLength(node.getAttribute('r'));
    const cx = parseLength(node.getAttribute('cx'));
    const cy = parseLength(node.getAttribute('cy'));
    return { x: cx - r, y: cy - r, width: r * 2, height: r * 2 };
  }

  if (tag === 'ellipse') {
    const rx = parseLength(node.getAttribute('rx'));
    const ry = parseLength(node.getAttribute('ry'));
    const cx = parseLength(node.getAttribute('cx'));
    const cy = parseLength(node.getAttribute('cy'));
    return { x: cx - rx, y: cy - ry, width: rx * 2, height: ry * 2 };
  }

  if (tag === 'polygon' || tag === 'polyline') {
    const points = String(node.getAttribute('points') || '')
      .trim()
      .split(/\s+/)
      .map((pair) => pair.split(',').map((part) => Number.parseFloat(part)))
      .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));

    if (points.length > 0) {
      return unionBoxes(
        points.map(([x, y]) => ({ x, y, width: 0, height: 0 }))
      );
    }
  }

  const children = Array.from(node.children || []);
  if (children.length > 0) {
    const childBoxes = children.map((child) => estimateBox(child)).filter((box) => box.width || box.height);
    if (childBoxes.length > 0) {
      return unionBoxes(childBoxes);
    }
  }

  const widthAttr = parseLength(node.getAttribute?.('width'));
  const heightAttr = parseLength(node.getAttribute?.('height'));
  if (widthAttr || heightAttr) {
    return {
      x: parseLength(node.getAttribute?.('x')),
      y: parseLength(node.getAttribute?.('y')),
      width: widthAttr,
      height: heightAttr,
    };
  }

  const textContent = (node.textContent || '').replace(/\s+/g, ' ').trim();
  if (textContent) {
    return estimateTextBox(node);
  }

  return { x: 0, y: 0, width: 0, height: 0 };
}

const { parseHTML } = await import(linkedomPath);
const { svgPathProperties } = await import(svgPathPropertiesPath);
const { window } = parseHTML('<!doctype html><html><head></head><body></body></html>');

globalThis.window = window;
globalThis.document = window.document;
globalThis.location = window.location;
Object.defineProperty(globalThis, 'navigator', { value: window.navigator, configurable: true });
globalThis.HTMLElement = window.HTMLElement;
globalThis.SVGElement = window.SVGElement;
globalThis.SVGGraphicsElement = window.SVGGraphicsElement || window.SVGElement;
globalThis.Element = window.Element;
globalThis.Node = window.Node;
globalThis.DOMParser = window.DOMParser;
globalThis.getComputedStyle = window.getComputedStyle;

class CSSStyleSheetPolyfill {
  constructor() {
    this.cssRules = [];
  }

  insertRule(rule, index = this.cssRules.length) {
    this.cssRules.splice(index, 0, { cssText: rule });
    return index;
  }

  replaceSync(text) {
    this.cssRules = [{ cssText: text }];
  }
}

globalThis.CSSStyleSheet = CSSStyleSheetPolyfill;

window.SVGElement.prototype.getBBox = function getBBox() {
  return estimateBox(this);
};

window.SVGElement.prototype.getComputedTextLength = function getComputedTextLength() {
  return estimateBox(this).width;
};

window.SVGElement.prototype.getBoundingClientRect = function getBoundingClientRect() {
  const box = estimateBox(this);
  return {
    ...box,
    top: box.y,
    left: box.x,
    right: box.x + box.width,
    bottom: box.y + box.height,
    x: box.x,
    y: box.y,
    toJSON() {
      return this;
    },
  };
};

const pathPrototype = window.SVGPathElement?.prototype || window.SVGElement.prototype;
pathPrototype.getTotalLength = function getTotalLength() {
  const d = this.getAttribute?.('d') || '';
  try {
    return new svgPathProperties(d).getTotalLength();
  } catch {
    return 0;
  }
};

pathPrototype.getPointAtLength = function getPointAtLength(distance) {
  const d = this.getAttribute?.('d') || '';
  try {
    const point = new svgPathProperties(d).getPointAtLength(distance);
    return { x: point.x, y: point.y };
  } catch {
    return { x: 0, y: 0 };
  }
};

function readStdin() {
  return new Promise((resolve, reject) => {
    let data = '';
    process.stdin.setEncoding('utf8');
    process.stdin.on('data', (chunk) => {
      data += chunk;
    });
    process.stdin.on('end', () => resolve(data));
    process.stdin.on('error', reject);
  });
}

const mermaid = await import(mermaidPath);
mermaid.default.initialize({
  startOnLoad: false,
  er: {
    diagramPadding: 80,
    entityPadding: 40,
    minEntityWidth: 260,
    minEntityHeight: 140,
    nodeSpacing: 420,
    rankSpacing: 260,
    layoutDirection: 'LR',
  },
});

const source = await readStdin();
const diagramIdIndex = process.argv.indexOf('--id');
const diagramId = diagramIdIndex >= 0 && process.argv[diagramIdIndex + 1]
  ? process.argv[diagramIdIndex + 1]
  : 'mermaid-diagram';

try {
  const { svg } = await mermaid.default.render(diagramId, source);
  process.stdout.write(svg.replace(/max-width:[^;"]+;?/g, 'max-width:100%;'));
} catch (error) {
  console.error(error?.stack || error?.message || String(error));
  process.exit(1);
}
