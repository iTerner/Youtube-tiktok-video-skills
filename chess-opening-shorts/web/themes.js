import * as THREE from 'three';

export const THEMES = {
  steel_blue: {
    name: 'steel_blue',
    light: '#ede4cd',
    dark: '#62819a',
    frame: '#212121',
    wall: '#495f76',
    wallTop: '#324355',
    table: '#2b2b28',
    frameWood: false,
  },
  olive_classic: {
    name: 'olive_classic',
    light: '#edeec5',
    dark: '#7f9759',
    frame: '#322d26',
    wall: '#2c2a24',
    wallTop: '#1d1b17',
    table: '#292622',
    frameWood: false,
  },
  lavender_purple: {
    name: 'lavender_purple',
    light: '#f2e8e8',
    dark: '#8d73a9',
    frame: '#312c2b',
    wall: '#272030',
    wallTop: '#1a1521',
    table: '#262129',
    frameWood: false,
  },
  forest_wood: {
    name: 'forest_wood',
    light: '#f5edc9',
    dark: '#7b9355',
    frame: '#4a3222',
    wall: '#121911',
    wallTop: '#0a0f0a',
    table: '#26201a',
    frameWood: true,
  },
  walnut_terracotta: {
    name: 'walnut_terracotta',
    light: '#f0e4d2',
    dark: '#a46850',
    frame: '#2a211c',
    wall: '#2a1e1a',
    wallTop: '#1b1310',
    table: '#261e1b',
    frameWood: true,
  },
};

function hexToRgb(hex) {
  const n = parseInt(hex.replace('#', ''), 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
}

function clampByte(v) {
  return Math.max(0, Math.min(255, Math.round(v)));
}

/**
 * Generates a 256x256 procedural texture with subtle 45-degree diagonal brushed hatching
 * (+/- 5% luminance) to replicate the tactile finish of @dailychesscoach dark squares.
 */
export function makeBrushedSquareTexture(hexColor) {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = hexColor;
  ctx.fillRect(0, 0, size, size);

  const { r, g, b } = hexToRgb(hexColor);
  const lighter = `rgba(${clampByte(r * 1.07)}, ${clampByte(g * 1.07)}, ${clampByte(b * 1.07)}, 0.42)`;
  const darker = `rgba(${clampByte(r * 0.92)}, ${clampByte(g * 0.92)}, ${clampByte(b * 0.92)}, 0.42)`;

  // Crisp 45-degree brushed diagonal hatching
  ctx.lineWidth = 2;
  const step = 8;
  for (let d = -size; d < size * 2; d += step) {
    ctx.strokeStyle = (Math.floor(d / step) % 2 === 0) ? lighter : darker;
    ctx.beginPath();
    ctx.moveTo(d, 0);
    ctx.lineTo(d + size, size);
    ctx.stroke();
  }

  // Secondary finer diagonal micro-sheen
  ctx.lineWidth = 1;
  ctx.strokeStyle = `rgba(255, 255, 255, 0.035)`;
  for (let d = -size; d < size * 2; d += 4) {
    ctx.beginPath();
    ctx.moveTo(d + 1, 0);
    ctx.lineTo(d + 1 + size, size);
    ctx.stroke();
  }

  // Subtle deterministic noise for matte-satin surface realism
  const imgData = ctx.getImageData(0, 0, size, size);
  const data = imgData.data;
  let seed = 1337;
  for (let i = 0; i < data.length; i += 4) {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    const delta = ((seed & 0xff) / 255 - 0.5) * 6;
    data[i] = clampByte(data[i] + delta);
    data[i + 1] = clampByte(data[i + 1] + delta);
    data[i + 2] = clampByte(data[i + 2] + delta);
  }
  ctx.putImageData(imgData, 0, 0);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 8;
  return tex;
}

/**
 * Generates a subtle warm satin texture for light squares.
 */
export function makeLightSquareTexture(hexColor) {
  const size = 128;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = hexColor;
  ctx.fillRect(0, 0, size, size);

  const imgData = ctx.getImageData(0, 0, size, size);
  const data = imgData.data;
  let seed = 4242;
  for (let i = 0; i < data.length; i += 4) {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    const delta = ((seed & 0xff) / 255 - 0.5) * 3.5;
    data[i] = clampByte(data[i] + delta);
    data[i + 1] = clampByte(data[i + 1] + delta);
    data[i + 2] = clampByte(data[i + 2] + delta);
  }
  ctx.putImageData(imgData, 0, 0);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/**
 * Generates a subtle vertical studio gradient texture for the backdrop wall.
 */
export function makeBackdropTexture(wallHex, wallTopHex) {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  grad.addColorStop(0.0, wallTopHex || wallHex);
  grad.addColorStop(0.55, wallHex);
  grad.addColorStop(1.0, wallTopHex || wallHex);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 512);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function getTheme(name) {
  return THEMES[name] || THEMES.steel_blue;
}
