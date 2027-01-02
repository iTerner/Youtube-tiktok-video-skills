import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { createBoard, parseSquare, squareToWorld } from './board.js';
import { createPieceMesh, preloadPieceModels } from './pieces.js';
import { OverlayManager } from './overlays.js';

const WIDTH = 1080;
const HEIGHT = 1920;
const DEFAULT_START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

// =========================================================================
// Scene, Renderer & 3-Point Studio Lighting + PMREM Reflections
// =========================================================================
const canvasRoot = document.getElementById('canvas-root');
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  preserveDrawingBuffer: true,
  powerPreference: 'high-performance',
});
renderer.setSize(WIDTH, HEIGHT, false);
renderer.setPixelRatio(1);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.97;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
canvasRoot.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color('#1d2530');

const pmrem = new THREE.PMREMGenerator(renderer);
const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environment = envTex;
scene.environmentIntensity = 0.45;

const camera = new THREE.PerspectiveCamera(34, WIDTH / HEIGHT, 0.1, 120);

// 3-point studio lighting matching Visual Bible
const hemiLight = new THREE.HemisphereLight(0xf6f8ff, 0x26262a, 0.36);
scene.add(hemiLight);

// Soft overhead-front-left key light casting short soft-edged shadows toward back-right (+X, -Z)
const keyLight = new THREE.DirectionalLight(0xfffaf2, 1.38);
keyLight.position.set(-5.2, 13.5, 6.2);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(2048, 2048);
keyLight.shadow.camera.near = 2;
keyLight.shadow.camera.far = 32;
keyLight.shadow.camera.left = -6.8;
keyLight.shadow.camera.right = 6.8;
keyLight.shadow.camera.top = 6.8;
keyLight.shadow.camera.bottom = -6.8;
keyLight.shadow.bias = -0.0005;
keyLight.shadow.normalBias = 0.025;
keyLight.shadow.radius = 3.5;
scene.add(keyLight);

// Subtle cool fill from opposite side so obsidian pieces never crush to pure black
const fillLight = new THREE.DirectionalLight(0xd9e6ff, 0.56);
fillLight.position.set(7.5, 6.8, 4.5);
scene.add(fillLight);

// Overhead rim/specular light for bright highlight bands on crowns & collars
const rimLight = new THREE.DirectionalLight(0xffffff, 0.78);
rimLight.position.set(0.6, 11.2, -7.8);
scene.add(rimLight);

// Root groups
const boardRoot = new THREE.Group();
scene.add(boardRoot);
const piecesRoot = new THREE.Group();
scene.add(piecesRoot);
const overlays = new OverlayManager(scene);

// DOM references
const badgesEl = document.getElementById('badges');
const captionsEl = document.getElementById('captions');
const bannerTopEl = document.getElementById('banner-top');
const bannerBoardEl = document.getElementById('banner-board');
const endcardEl = document.getElementById('endcard');
const endcardCtaEl = document.getElementById('endcard-cta');
const endcardHandleEl = document.getElementById('endcard-handle');

// =========================================================================
// Piece Pool & Board State Helpers
// =========================================================================
let activeTimeline = null;
let currentPerspective = 'white';
let currentTheme = 'steel_blue';

/** Pool keyed by `${type}_${color}` -> array of piece groups */
const piecePool = new Map();
const poolCursor = new Map();

function clearPiecePool() {
  for (const list of piecePool.values()) {
    for (const grp of list) {
      piecesRoot.remove(grp);
    }
  }
  piecePool.clear();
  poolCursor.clear();
}

function resetPoolFrame() {
  for (const [key, list] of piecePool.entries()) {
    poolCursor.set(key, 0);
    for (const grp of list) {
      grp.visible = false;
      grp.position.set(0, 0, 0);
      grp.rotation.set(0, 0, 0);
      grp.quaternion.identity();
      grp.scale.set(1, 1, 1);
      grp.userData.setDanger(false);
      grp.userData.setOpacity(1.0);
      grp.userData.aoDisc.visible = true;
      grp.userData.aoDisc.scale.setScalar(1);
    }
  }
}

function acquirePiece(type, color) {
  const key = `${type.toLowerCase()}_${color}`;
  if (!piecePool.has(key)) {
    piecePool.set(key, []);
    poolCursor.set(key, 0);
  }
  const list = piecePool.get(key);
  const idx = poolCursor.get(key);
  let grp;
  if (idx < list.length) {
    grp = list[idx];
  } else {
    grp = createPieceMesh(type, color, currentPerspective);
    piecesRoot.add(grp);
    list.push(grp);
  }
  poolCursor.set(key, idx + 1);
  grp.visible = true;
  return grp;
}

function fenToBoardMap(fen) {
  const actualFen = (!fen || fen === 'start') ? DEFAULT_START_FEN : fen;
  const placement = actualFen.split(' ')[0];
  const ranks = placement.split('/');
  const map = new Map();
  for (let r = 0; r < 8; r++) {
    const rankNum = 8 - r;
    let fileIdx = 0;
    const row = ranks[r] || '';
    for (let i = 0; i < row.length; i++) {
      const ch = row[i];
      if (ch >= '1' && ch <= '8') {
        fileIdx += parseInt(ch, 10);
      } else {
        const sq = String.fromCharCode(97 + fileIdx) + String(rankNum);
        const isWhite = ch === ch.toUpperCase();
        map.set(sq, { type: ch.toLowerCase(), color: isWhite ? 'white' : 'black' });
        fileIdx += 1;
      }
    }
  }
  return map;
}

function findKingSquare(boardMap, color) {
  for (const [sq, p] of boardMap.entries()) {
    if (p.type === 'k' && p.color === color) return sq;
  }
  return null;
}

function clamp01(v) {
  return Math.max(0, Math.min(1, v));
}

function easeInOutCubic(x) {
  const u = clamp01(x);
  return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
}

function easeInOutQuint(x) {
  const u = clamp01(x);
  return u < 0.5 ? 16 * u * u * u * u * u : 1 - Math.pow(-2 * u + 2, 5) / 2;
}

function easeOutCubic(x) {
  return 1 - Math.pow(1 - clamp01(x), 3);
}

function elasticPopScale(u) {
  const c = clamp01(u);
  if (c <= 0) return 0.02;
  if (c < 0.72) {
    return THREE.MathUtils.lerp(0.05, 1.08, easeOutCubic(c / 0.72));
  }
  return THREE.MathUtils.lerp(1.08, 1.0, easeInOutCubic((c - 0.72) / 0.28));
}

// =========================================================================
// Move-Aware & Preset Smooth Camera Rig
// =========================================================================
function getCameraPose(camSpec, perspective) {
  const preset = camSpec.preset || 'wide';
  const focusSq = camSpec.focus_sq || null;
  const focusWorld = focusSq ? squareToWorld(focusSq, perspective) : new THREE.Vector3(0, 0, 0);
  const hasExplicitTarget = camSpec.target_x != null || camSpec.target_z != null;
  const zoom = (camSpec.zoom != null && Number.isFinite(camSpec.zoom)) ? camSpec.zoom : 1.0;
  const yawDeg = (camSpec.yaw_deg != null && Number.isFinite(camSpec.yaw_deg)) ? camSpec.yaw_deg : 0.0;
  const hasPitch = camSpec.pitch_deg != null && Number.isFinite(camSpec.pitch_deg);
  const kSign = perspective === 'white' ? 1 : -1;

  if (preset === 'hover_mate') {
    const rawX = camSpec.target_x != null ? camSpec.target_x : focusWorld.x;
    const rawZ = camSpec.target_z != null ? camSpec.target_z : focusWorld.z;
    const fx = THREE.MathUtils.clamp(rawX, -2.8, 2.8);
    const fz = THREE.MathUtils.clamp(rawZ, -2.8, 2.8);
    return {
      pos: new THREE.Vector3(fx * 0.75 + 2.0, 8.8, fz + 10.2),
      target: new THREE.Vector3(fx, 1.05, fz),
      fov: 33,
    };
  }

  if (preset === 'mate_low') {
    const rawX = camSpec.target_x != null ? camSpec.target_x : focusWorld.x;
    const rawZ = camSpec.target_z != null ? camSpec.target_z : focusWorld.z;
    const fx = THREE.MathUtils.clamp(rawX, -2.8, 2.8);
    const fz = THREE.MathUtils.clamp(rawZ, -2.8, 2.8);
    // Reference-grade low-angle hero close-up (~24° pitch, distance ~8.6, yaw ~12°)
    // framing both the mating piece and the full fallen red king (including cross finial) inside 9:16
    const matePitchDeg = hasPitch ? THREE.MathUtils.clamp(camSpec.pitch_deg, 18, 36) : 24.0;
    const mateYawDeg = Math.abs(yawDeg) > 0.01 ? THREE.MathUtils.clamp(yawDeg, -35, 35) : 12.0;
    const mateDist = 8.6;
    const pitchRad = THREE.MathUtils.degToRad(matePitchDeg);
    const yawRad = THREE.MathUtils.degToRad(mateYawDeg);
    const dy = mateDist * Math.sin(pitchRad);
    const horiz = mateDist * Math.cos(pitchRad);
    const dx = horiz * Math.sin(yawRad);
    const dz = horiz * Math.cos(yawRad);
    const target = new THREE.Vector3(fx + 0.12 * kSign, 0.30, fz + 0.36);
    return {
      pos: new THREE.Vector3(target.x + dx, target.y + dy, target.z + dz),
      target,
      fov: 42,
    };
  }

  // Move-aware dynamic framing when timeline supplies target_x/target_z, zoom, yaw_deg, or pitch_deg
  if (hasExplicitTarget || Math.abs(zoom - 1.0) > 0.01 || Math.abs(yawDeg) > 0.01 || hasPitch) {
    const rawTx = camSpec.target_x != null ? camSpec.target_x : (focusSq ? focusWorld.x : 0.0);
    const rawTz = camSpec.target_z != null ? camSpec.target_z : (focusSq ? focusWorld.z : 0.0);
    const tx = THREE.MathUtils.clamp(rawTx, -2.8, 2.8);
    const tz = THREE.MathUtils.clamp(rawTz, -2.8, 2.8);
    const clampedZoom = THREE.MathUtils.clamp(zoom, 0.9, 2.0);
    const invZoom = 1.0 / clampedZoom;

    const targetY = hasPitch
      ? THREE.MathUtils.lerp(0.12, 0.45, clamp01((45 - camSpec.pitch_deg) / 20))
      : 0.12;
    const target = new THREE.Vector3(tx, targetY, tz - 0.55 * invZoom);

    const dx0 = tx * 0.82 - tx;
    const dy0 = 21.8 * invZoom - 0.12;
    const dz0 = (17.6 + 0.55) * invZoom;
    const dist = Math.hypot(dy0, dz0);

    let dy = dy0;
    let horiz = dz0;
    if (hasPitch) {
      const pitchRad = THREE.MathUtils.degToRad(THREE.MathUtils.clamp(camSpec.pitch_deg, 18, 72));
      dy = dist * Math.sin(pitchRad);
      horiz = dist * Math.cos(pitchRad);
    }

    const yawRad = THREE.MathUtils.degToRad(THREE.MathUtils.clamp(yawDeg, -35, 35));
    const rx = dx0 * Math.cos(yawRad) + horiz * Math.sin(yawRad);
    const rz = -dx0 * Math.sin(yawRad) + horiz * Math.cos(yawRad);

    return {
      pos: new THREE.Vector3(target.x + rx, target.y + dy, target.z + rz),
      target,
      fov: 34,
    };
  }

  switch (preset) {
    case 'zoom_kingside':
      return {
        pos: new THREE.Vector3(2.8 * kSign, 13.2, 11.2),
        target: new THREE.Vector3(1.5 * kSign, 0.2, -1.1),
        fov: 32,
      };
    case 'zoom_queenside':
      return {
        pos: new THREE.Vector3(-2.8 * kSign, 13.2, 11.2),
        target: new THREE.Vector3(-1.5 * kSign, 0.2, -1.1),
        fov: 32,
      };
    case 'zoom_center':
      return {
        pos: new THREE.Vector3(focusWorld.x * 0.45 + 0.8, 14.2, 12.2),
        target: new THREE.Vector3(focusWorld.x * 0.55, 0.2, focusWorld.z * 0.45 - 0.4),
        fov: 32,
      };
    case 'wide':
    default:
      // ~51° pitch framed for 9:16 portrait with fuller board presence (~11% closer)
      return {
        pos: new THREE.Vector3(0.0, 19.6, 15.8),
        target: new THREE.Vector3(0.0, 0.0, -0.55),
        fov: 34,
      };
  }
}

function updateCamera(t) {
  const tl = activeTimeline;
  const cams = (tl && tl.cameras && tl.cameras.length > 0)
    ? tl.cameras
    : [{ t_start: 0, t_end: 999, preset: 'wide', focus_sq: null, target_x: null, target_z: null, zoom: 1.0 }];

  // Find latest camera cue with t_start <= t
  let curIdx = 0;
  for (let i = 0; i < cams.length; i++) {
    if (t >= cams[i].t_start) curIdx = i;
  }

  const curCam = cams[curIdx];
  const curPose = getCameraPose(curCam, currentPerspective);

  let pos = curPose.pos.clone();
  let target = curPose.target.clone();
  let fov = curPose.fov;

  // Smooth 1.10s quintic ease-in-out studio dolly transition from previous camera state
  const transDur = 1.10;
  const isMatePreset = (c) => c && (c.preset === 'mate_low' || c.preset === 'hover_mate');
  const curIsMate = isMatePreset(curCam);
  let breathAmp = curIsMate ? 0.0 : 0.015;

  if (curIdx > 0 && (t - curCam.t_start) < transDur) {
    const prevCam = cams[curIdx - 1];
    const prevPose = getCameraPose(prevCam, currentPerspective);
    const u = easeInOutQuint((t - curCam.t_start) / transDur);
    pos.lerpVectors(prevPose.pos, curPose.pos, u);
    target.lerpVectors(prevPose.target, curPose.target, u);
    fov = THREE.MathUtils.lerp(prevPose.fov, curPose.fov, u);
    const prevAmp = isMatePreset(prevCam) ? 0.0 : 0.015;
    breathAmp = THREE.MathUtils.lerp(prevAmp, curIsMate ? 0.0 : 0.015, u);
  }

  // Subtle living breathing drift (±1.5% slow sinusoidal distance breathing over an 8s cycle
  // during non-mate holds, frozen once endcard starts) — keeps steady shots alive without
  // shifting lateral framing or exposing dark table void
  const driftT = (tl && tl.endcard_start != null) ? Math.min(t, tl.endcard_start) : t;
  if (breathAmp > 0) {
    const breathScale = 1.0 + breathAmp * Math.sin((driftT * Math.PI * 2) / 8.0);
    pos.sub(target).multiplyScalar(breathScale).add(target);
  }

  camera.fov = fov;
  camera.position.copy(pos);
  camera.lookAt(target);
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld(true);
}

// =========================================================================
// Floating Chess.com-Style Move Evaluation Badges (3D -> 2D Projection)
// =========================================================================
const BADGE_CLASS_MAP = {
  '!!': 'badge-brilliant',
  '!': 'badge-great',
  '??': 'badge-blunder',
  '?': 'badge-mistake',
  '!?': 'badge-interesting',
};

function updateBadges(t) {
  if (!badgesEl) return;
  const tl = activeTimeline;
  if (!tl || !tl.badges || tl.badges.length === 0 || (tl.endcard_start != null && t >= tl.endcard_start)) {
    if (badgesEl.childElementCount > 0) badgesEl.innerHTML = '';
    return;
  }

  badgesEl.innerHTML = '';
  for (let i = 0; i < tl.badges.length; i++) {
    const b = tl.badges[i];
    if (t < b.t_start || t > b.t_end) continue;

    const worldPos = squareToWorld(b.sq, currentPerspective);
    // Anchor tightly to the piece's upper-right shoulder
    const anchor = new THREE.Vector3(worldPos.x + 0.28, 1.25, worldPos.z - 0.22);
    anchor.project(camera);
    if (anchor.z > 1.0) continue;

    const sx = (anchor.x * 0.5 + 0.5) * WIDTH;
    const sy = (-anchor.y * 0.5 + 0.5) * HEIGHT;

    const age = t - b.t_start;
    const dtOut = b.t_end - t;
    const cls = BADGE_CLASS_MAP[b.symbol] || 'badge-great';

    // Elastic overshoot pop-in over 0.32s: scale 0 -> 1.34 -> 0.92 -> 1.06 -> 1.0, tilt -16° -> +5° -> 0°
    let scale = 1.0;
    let rotDeg = 0.0;
    let bobY = 0.0;
    if (age < 0.32) {
      const u = clamp01(age / 0.32);
      if (u < 0.42) {
        scale = 1.34 * easeOutCubic(u / 0.42);
      } else if (u < 0.68) {
        scale = THREE.MathUtils.lerp(1.34, 0.92, easeInOutCubic((u - 0.42) / 0.26));
      } else if (u < 0.86) {
        scale = THREE.MathUtils.lerp(0.92, 1.06, easeInOutCubic((u - 0.68) / 0.18));
      } else {
        scale = THREE.MathUtils.lerp(1.06, 1.0, easeInOutCubic((u - 0.86) / 0.14));
      }

      if (u < 0.48) {
        rotDeg = THREE.MathUtils.lerp(-16, 5, easeOutCubic(u / 0.48));
      } else {
        rotDeg = THREE.MathUtils.lerp(5, 0, easeInOutCubic((u - 0.48) / 0.52));
      }
    } else {
      // Gentle continuous floating bob & subtle pulse while visible
      const bobPhase = (age - 0.32) * 5.0;
      bobY = Math.sin(bobPhase) * 4.5;
      scale = 1.0 + 0.035 * Math.sin(bobPhase);
    }

    const fadeIn = clamp01(age / 0.05);
    const fadeOut = clamp01(dtOut / 0.16);
    const alpha = Math.min(fadeIn, fadeOut);
    if (dtOut < 0.16) {
      scale *= 0.85 + 0.15 * fadeOut;
    }

    // Expanding halo ring burst behind badge on pop-in (scale 1.0 -> 1.9, opacity 0.78 -> 0 over 0.45s)
    if (age >= 0 && age < 0.45) {
      const haloU = clamp01(age / 0.45);
      const haloEase = easeOutCubic(haloU);
      const haloScale = 1.0 + 0.9 * haloEase;
      const haloAlpha = 0.78 * (1.0 - haloEase) * fadeOut;
      if (haloAlpha > 0.005) {
        const haloEl = document.createElement('div');
        haloEl.className = `move-badge-halo ${cls}`;
        haloEl.style.left = `${sx.toFixed(1)}px`;
        haloEl.style.top = `${(sy + bobY).toFixed(1)}px`;
        haloEl.style.transform = `translate(-50%, -50%) scale(${haloScale.toFixed(4)})`;
        haloEl.style.opacity = haloAlpha.toFixed(3);
        badgesEl.appendChild(haloEl);
      }
    }

    const el = document.createElement('div');
    el.className = `move-badge ${cls}`;
    el.textContent = b.symbol;
    el.style.left = `${sx.toFixed(1)}px`;
    el.style.top = `${(sy + bobY).toFixed(1)}px`;
    el.style.transform = `translate(-50%, -50%) rotate(${rotDeg.toFixed(2)}deg) scale(${scale.toFixed(4)})`;
    el.style.opacity = alpha.toFixed(3);
    badgesEl.appendChild(el);
  }
}

// =========================================================================
// DOM Overlay Updates (Captions, Top/Board Banners, Endcard)
// =========================================================================
let lastCaptionKey = null;
let lastTopBannerKey = null;
let lastBoardBannerKey = null;

function updateCaptions(t) {
  const tl = activeTimeline;
  if (!tl || !tl.captions || tl.captions.length === 0 || (tl.endcard_start != null && t >= tl.endcard_start)) {
    captionsEl.classList.add('hidden');
    lastCaptionKey = null;
    return;
  }

  let active = null;
  for (let i = tl.captions.length - 1; i >= 0; i--) {
    const c = tl.captions[i];
    if (t >= c.t_start && t <= c.t_end) {
      active = c;
      break;
    }
  }

  if (!active || !active.words || active.words.length === 0) {
    captionsEl.classList.add('hidden');
    lastCaptionKey = null;
    return;
  }

  captionsEl.classList.remove('hidden');
  const key = `${active.t_start}_${active.words.map((w) => w.text).join('|')}`;
  if (key !== lastCaptionKey) {
    lastCaptionKey = key;
    captionsEl.innerHTML = '';
    for (const w of active.words) {
      const span = document.createElement('span');
      span.className = `pill ${w.color || 'black'}`;
      span.textContent = w.text;
      captionsEl.appendChild(span);
    }
  }

  // Snappy 55ms pop-in (scale 0.90 -> 1.0, opacity 0.45 -> 1.0 in 30ms) so text hits on the syllable
  const dtCap = t - active.t_start;
  const popU = easeOutCubic(dtCap / 0.055);
  const scale = 0.90 + 0.10 * popU;
  captionsEl.style.transform = `translateX(-50%) scale(${scale.toFixed(4)})`;
  captionsEl.style.opacity = String(0.45 + 0.55 * clamp01(dtCap / 0.03));
}

function renderBannerHtml(b) {
  if (b.color === 'mystery' || (b.blanks && b.blanks > 0)) {
    const count = Math.max(4, Math.min(12, b.blanks || 7));
    const boxes = '<span class="mystery-box">?</span>'.repeat(count);
    // Support explicit placeholder "[]" or "____" or inject between THE ... GAMBIT/DEFENSE/TRAP/OPENING ?
    let html = b.text;
    if (/\[.*?\]|_{2,}/.test(html)) {
      html = html.replace(/(\[\]|\[[^\]]*\]|_{2,})/, `<span class="mystery-boxes">${boxes}</span>`);
    } else if (/^THE\s+(GAMBIT|DEFENSE|TRAP|OPENING|ATTACK|MATE)\b/i.test(html)) {
      html = html.replace(/^(THE)\s+((?:GAMBIT|DEFENSE|TRAP|OPENING|ATTACK|MATE).*)$/i, `$1 <span class="mystery-boxes">${boxes}</span> $2`);
    } else {
      html = `${html} <span class="mystery-boxes">${boxes}</span>`;
    }
    return `<div class="mystery-wrap"><div class="mystery-eyebrow">GUESS THE NAME</div><div class="banner-pill mystery">${html}</div></div>`;
  }
  if (b.text && b.text.toUpperCase().includes('CHECKMATE')) {
    return `<div class="banner-pill banner-checkmate">${b.text}</div>`;
  }
  const colorCls = b.color || 'yellow';
  return `<div class="banner-pill ${colorCls}">${b.text}</div>`;
}

function updateBannerSlot(slotEl, slotName, t) {
  const tl = activeTimeline;
  if (!tl || !tl.banners || (tl.endcard_start != null && t >= tl.endcard_start)) {
    slotEl.classList.add('hidden');
    slotEl.classList.remove('slot-checkmate');
    if (slotName === 'top') lastTopBannerKey = null;
    else lastBoardBannerKey = null;
    return;
  }

  let active = null;
  for (let i = tl.banners.length - 1; i >= 0; i--) {
    const b = tl.banners[i];
    if (b.slot === slotName && t >= b.t_start && t <= b.t_end) {
      active = b;
      break;
    }
  }

  if (!active) {
    slotEl.classList.add('hidden');
    slotEl.classList.remove('slot-checkmate');
    if (slotName === 'top') lastTopBannerKey = null;
    else lastBoardBannerKey = null;
    return;
  }

  const isCheckmate = Boolean(active.text && active.text.toUpperCase().includes('CHECKMATE'));
  slotEl.classList.remove('hidden');
  slotEl.classList.toggle('slot-checkmate', isCheckmate);
  const key = `${active.t_start}_${active.text}_${active.color}_${active.blanks || 0}`;
  const prevKey = slotName === 'top' ? lastTopBannerKey : lastBoardBannerKey;
  if (key !== prevKey) {
    if (slotName === 'top') lastTopBannerKey = key;
    else lastBoardBannerKey = key;
    slotEl.innerHTML = renderBannerHtml(active);
  }

  const dtIn = t - active.t_start;
  const dtOut = active.t_end - t;
  const popU = easeOutCubic(dtIn / 0.12);
  const scale = 0.78 + 0.22 * popU + (dtIn < 0.16 ? Math.sin((dtIn / 0.16) * Math.PI) * 0.06 : 0);
  const alpha = Math.min(clamp01(dtIn / 0.08), clamp01(dtOut / 0.14));
  const rot = isCheckmate ? -3.5 : (slotName === 'top' ? -2 : -4);
  slotEl.style.transform = `translateX(-50%) rotate(${rot}deg) scale(${scale.toFixed(4)})`;
  slotEl.style.opacity = alpha.toFixed(3);
}

function updateEndcard(t) {
  const tl = activeTimeline;
  if (!tl || tl.endcard_start == null || t < tl.endcard_start) {
    endcardEl.classList.add('hidden');
    endcardEl.style.opacity = '0';
    return;
  }
  endcardEl.classList.remove('hidden');
  const u = easeOutCubic((t - tl.endcard_start) / 0.35);
  endcardEl.style.opacity = u.toFixed(3);
  endcardCtaEl.textContent = tl.endcard_cta || 'FOLLOW FOR A NEW TRAP EVERY DAY';
  if (tl.endcard_handle) {
    endcardHandleEl.textContent = tl.endcard_handle;
    endcardHandleEl.classList.remove('hidden');
  } else {
    endcardHandleEl.classList.add('hidden');
  }
}

// =========================================================================
// Deterministic Core: loadTimeline & renderAt(t)
// =========================================================================
function rebuildBoard(themeName, perspective) {
  currentTheme = themeName || 'steel_blue';
  currentPerspective = perspective || 'white';
  while (boardRoot.children.length > 0) {
    boardRoot.remove(boardRoot.children[0]);
  }
  boardRoot.add(createBoard(currentTheme, currentPerspective));
  clearPiecePool();
}

export function loadTimeline(tl) {
  activeTimeline = tl;
  lastCaptionKey = null;
  lastTopBannerKey = null;
  lastBoardBannerKey = null;
  rebuildBoard(tl.theme || 'steel_blue', tl.perspective || 'white');
  renderAt(0);
}

function getMoveActiveStart(mv) {
  if (mv.hover_mate && mv.t_hover_start != null) {
    return mv.t_hover_start;
  }
  return mv.t_start;
}

function applyMatedKingTilt(grp, pos, mateAttackFrom, matedElapsed, matedStandU) {
  const fallU = clamp01(matedElapsed / 0.35);
  const targetAngle = (80 * Math.PI) / 180;
  let angle;
  if (fallU < 0.78) {
    const u = fallU / 0.78;
    angle = targetAngle * (u * u);
  } else {
    const bU = (fallU - 0.78) / 0.22;
    angle = targetAngle - Math.sin(bU * Math.PI) * 0.08;
  }
  angle *= (1.0 - clamp01(matedStandU));
  if (angle <= 1e-4) return;
  // Tip away from the attacking piece (right-hand rule: axis = up x dir = (dir.z, 0, -dir.x))
  const atkPos = mateAttackFrom ? squareToWorld(mateAttackFrom, currentPerspective) : new THREE.Vector3(0, 0, 1);
  const dir = pos.clone().sub(atkPos);
  dir.y = 0;
  if (dir.lengthSq() < 1e-4) dir.set(0, 0, -1);
  dir.normalize();
  // Slight forward bias so fallen king displays cleanly toward the camera without clipping back-rank pieces
  dir.z += 0.35;
  dir.normalize();
  const axis = new THREE.Vector3(dir.z, 0, -dir.x).normalize();
  grp.quaternion.setFromAxisAngle(axis, angle);
  grp.position.y = Math.sin(angle) * 0.22;
}

export function renderAt(t) {
  resetPoolFrame();
  overlays.clear();

  if (!activeTimeline) {
    updateCamera(t);
    renderer.render(scene, camera);
    return;
  }

  const tl = activeTimeline;
  const moves = tl.moves || [];

  // 1. Determine the last completed move (t >= mv.t_end) and any currently active moves
  let lastCompletedIdx = -1;
  for (let i = 0; i < moves.length; i++) {
    if (t >= moves[i].t_end) {
      lastCompletedIdx = i;
    }
  }

  // Base static board from last completed move (pure function of t)
  const baseFen = lastCompletedIdx >= 0 ? moves[lastCompletedIdx].fen_after : tl.initial_fen;
  const boardMap = fenToBoardMap(baseFen);

  // Find active move(s) where t is in [activeStart, t_end)
  const activeMoves = [];
  for (let i = lastCompletedIdx + 1; i < moves.length; i++) {
    const mv = moves[i];
    const startT = getMoveActiveStart(mv);
    if (t >= startT && t < mv.t_end) {
      activeMoves.push({ mv, idx: i });
    }
  }

  // Exact physical RESET rewind: uses rMv.rewind_steps (exact piece trajectory from chess.Board)
  // when available, with greedy diff fallback for older timelines. Untouched pieces stay 100% solid,
  // moved pieces slide back to their exact origins, and restored captured pieces elastic-pop in!
  const activeReset = activeMoves.find(({ mv }) => mv.is_rewind && mv.san === 'RESET');
  if (activeReset) {
    const rMv = activeReset.mv;
    const resetDur = Math.max(0.05, rMv.t_end - rMv.t_start);
    const resetU = clamp01((t - rMv.t_start) / resetDur);
    const slideU = easeInOutCubic(resetU);
    const afterMap = fenToBoardMap(rMv.fen_after);
    const steps = Array.isArray(rMv.rewind_steps) ? rMv.rewind_steps : [];

    // If resetting out of a checkmate position, smoothly stand the mated king upright instead of snapping
    let resetMatedKingSq = null;
    let resetMatedElapsed = 0;
    let resetMateAttackFrom = null;
    let resetStandU = 1.0;
    if (lastCompletedIdx >= 0 && moves[lastCompletedIdx].is_mate) {
      const lastMv = moves[lastCompletedIdx];
      const enemyColor = lastMv.color === 'white' ? 'black' : 'white';
      resetMatedKingSq = lastMv.check_king_sq || findKingSquare(boardMap, enemyColor);
      resetMatedElapsed = t - lastMv.t_end;
      const attackers = (Array.isArray(lastMv.check_attacker_sqs) && lastMv.check_attacker_sqs.length > 0)
        ? lastMv.check_attacker_sqs
        : [lastMv.to_sq];
      resetMateAttackFrom = attackers[0] || lastMv.to_sq;
      resetStandU = easeInOutCubic(clamp01((t - rMv.t_start) / Math.min(0.24, resetDur)));
    }

    if (steps.length > 0) {
      // Trace exact net trajectories of all pieces across every popped ply
      const curBySq = new Map();
      const allTracked = [];
      for (const [sq, p] of boardMap.entries()) {
        const entry = { startSq: sq, curSq: sq, type: p.type, color: p.color, moved: false };
        curBySq.set(sq, entry);
        allTracked.push(entry);
      }

      for (const st of steps) {
        const mover = curBySq.get(st.from_sq);
        if (mover) {
          curBySq.delete(st.from_sq);
          mover.curSq = st.to_sq;
          mover.type = st.piece || mover.type;
          mover.moved = true;
          curBySq.set(st.to_sq, mover);
        }
        if (st.rook_from_sq && st.rook_to_sq) {
          const rook = curBySq.get(st.rook_from_sq);
          if (rook) {
            curBySq.delete(st.rook_from_sq);
            rook.curSq = st.rook_to_sq;
            rook.moved = true;
            curBySq.set(st.rook_to_sq, rook);
          }
        }
        if (st.restored_sq && st.restored_piece) {
          const restoredEntry = {
            startSq: null,
            curSq: st.restored_sq,
            type: st.restored_piece,
            color: st.restored_color || 'white',
            moved: false,
          };
          curBySq.set(st.restored_sq, restoredEntry);
          allTracked.push(restoredEntry);
        }
      }

      const popU = clamp01((resetU - 0.20) / 0.70);
      const pScale = popU > 0.01 ? elasticPopScale(popU) : 0.0;
      const pAlpha = popU > 0.01 ? easeOutCubic(popU) : 0.0;

      for (const entry of allTracked) {
        if (entry.startSq !== null && entry.startSq === entry.curSq) {
          // 100% solid static piece (unchanged net square)
          const grp = acquirePiece(entry.type, entry.color);
          const pos = squareToWorld(entry.curSq, currentPerspective);
          grp.position.copy(pos);
          if (entry.type === 'n') {
            grp.userData.setKnightYaw(pos.x);
          }
          if (resetMatedKingSq === entry.curSq) {
            applyMatedKingTilt(grp, pos, resetMateAttackFrom, resetMatedElapsed, resetStandU);
          }
        } else if (entry.startSq !== null) {
          // Physically slide back from pre-reset square to exact restored origin square
          const fromPos = squareToWorld(entry.startSq, currentPerspective);
          const toPos = squareToWorld(entry.curSq, currentPerspective);
          const grp = acquirePiece(entry.type, entry.color);
          grp.position.lerpVectors(fromPos, toPos, slideU);
          const peak = entry.type === 'n' ? 0.78 : 0.24;
          grp.position.y = Math.sin(resetU * Math.PI) * peak;
          if (entry.type === 'n') {
            grp.userData.setKnightYaw(grp.position.x);
          }
        } else if (popU > 0.01) {
          // Restored captured piece elastic-pops back onto its final restored square
          const grp = acquirePiece(entry.type, entry.color);
          const pos = squareToWorld(entry.curSq, currentPerspective);
          grp.position.copy(pos);
          grp.scale.setScalar(pScale);
          if (entry.type === 'n') {
            grp.userData.setKnightYaw(pos.x);
          }
          grp.userData.setOpacity(pAlpha);
        }
      }
    } else {
      // Fallback greedy diff for legacy timelines without rewind_steps
      const unchanged = new Set();
      for (const [sq, p] of boardMap.entries()) {
        const ap = afterMap.get(sq);
        if (ap && ap.type === p.type && ap.color === p.color) {
          unchanged.add(sq);
        }
      }
      for (const sq of unchanged) {
        const p = boardMap.get(sq);
        const grp = acquirePiece(p.type, p.color);
        const pos = squareToWorld(sq, currentPerspective);
        grp.position.copy(pos);
        if (p.type === 'n') {
          grp.userData.setKnightYaw(pos.x);
        }
      }
      const removed = [];
      for (const [sq, p] of boardMap.entries()) {
        if (!unchanged.has(sq)) removed.push({ sq, type: p.type, color: p.color, matched: false });
      }
      const added = [];
      for (const [sq, p] of afterMap.entries()) {
        if (!unchanged.has(sq)) added.push({ sq, type: p.type, color: p.color, matched: false });
      }
      const slides = [];
      for (const rem of removed) {
        const rPos = squareToWorld(rem.sq, currentPerspective);
        let best = null;
        let bestDist = Infinity;
        for (const add of added) {
          if (add.matched || add.type !== rem.type || add.color !== rem.color) continue;
          const aPos = squareToWorld(add.sq, currentPerspective);
          const d = rPos.distanceToSquared(aPos);
          if (d < bestDist) {
            bestDist = d;
            best = add;
          }
        }
        if (best) {
          rem.matched = true;
          best.matched = true;
          slides.push({ fromSq: rem.sq, toSq: best.sq, type: rem.type, color: rem.color });
        }
      }
      for (const s of slides) {
        const fromPos = squareToWorld(s.fromSq, currentPerspective);
        const toPos = squareToWorld(s.toSq, currentPerspective);
        const grp = acquirePiece(s.type, s.color);
        grp.position.lerpVectors(fromPos, toPos, slideU);
        const peak = s.type === 'n' ? 0.78 : 0.24;
        grp.position.y = Math.sin(resetU * Math.PI) * peak;
        if (s.type === 'n') {
          grp.userData.setKnightYaw(grp.position.x);
        }
      }
      const popU = clamp01((resetU - 0.20) / 0.70);
      if (popU > 0.01) {
        const pScale = elasticPopScale(popU);
        const pAlpha = easeOutCubic(popU);
        for (const add of added) {
          if (add.matched) continue;
          const grp = acquirePiece(add.type, add.color);
          const pos = squareToWorld(add.sq, currentPerspective);
          grp.position.copy(pos);
          grp.scale.setScalar(pScale);
          if (add.type === 'n') {
            grp.userData.setKnightYaw(pos.x);
          }
          grp.userData.setOpacity(pAlpha);
        }
      }
      const shrinkU = 1.0 - clamp01(resetU / 0.42);
      if (shrinkU > 0.02) {
        for (const rem of removed) {
          if (rem.matched) continue;
          const grp = acquirePiece(rem.type, rem.color);
          const pos = squareToWorld(rem.sq, currentPerspective);
          grp.position.copy(pos);
          grp.scale.setScalar(Math.max(0.05, shrinkU));
          grp.userData.setOpacity(shrinkU);
        }
      }
    }

    updateCamera(t);
    updateBadges(t);
    updateCaptions(t);
    updateBannerSlot(bannerTopEl, 'top', t);
    updateBannerSlot(bannerBoardEl, 'board', t);
    updateEndcard(t);
    renderer.render(scene, camera);
    return;
  }

  // Track danger squares (check, mate, red_highlights)
  const dangerSquares = new Set();
  for (const rh of (tl.red_highlights || [])) {
    if (t >= rh.t_start && t <= rh.t_end) {
      dangerSquares.add(rh.sq);
      overlays.setRedCheckSquare(rh.sq, 1.0, (t - rh.t_start) * 2.2, currentPerspective);
    }
  }

  // Check / Mate visual state from the most recent completed move
  let matedKingSq = null;
  let matedElapsed = 0;
  let matedStandU = 0;
  let mateAttackFrom = null;
  if (lastCompletedIdx >= 0) {
    const lastMv = moves[lastCompletedIdx];
    const nextMove = lastCompletedIdx + 1 < moves.length ? moves[lastCompletedIdx + 1] : null;
    const checkStillActive = !nextMove || t < nextMove.t_start;
    const enemyColor = lastMv.color === 'white' ? 'black' : 'white';
    const kingSq = lastMv.check_king_sq || findKingSquare(boardMap, enemyColor);
    const attackers = (Array.isArray(lastMv.check_attacker_sqs) && lastMv.check_attacker_sqs.length > 0)
      ? lastMv.check_attacker_sqs
      : [lastMv.to_sq];

    if (lastMv.is_mate && kingSq) {
      const rewindingOut = Boolean(nextMove && nextMove.is_rewind && t >= nextMove.t_start);
      matedKingSq = kingSq;
      matedElapsed = t - lastMv.t_end;
      mateAttackFrom = attackers[0] || lastMv.to_sq;
      if (rewindingOut) {
        // Smoothly stand the mated king back upright and clear crimson danger highlight as soon as rewind begins
        const standDur = Math.min(0.24, Math.max(0.08, nextMove.t_end - nextMove.t_start));
        matedStandU = easeInOutCubic(clamp01((t - nextMove.t_start) / standDur));
      } else {
        dangerSquares.add(kingSq);
        overlays.setRedCheckSquare(kingSq, 1.0, matedElapsed * 2.4, currentPerspective);

        // Double concentric white + red shockwave expanding on impact
        if (matedElapsed >= 0 && matedElapsed < 0.85) {
          overlays.drawMateShockwave(lastMv.to_sq, matedElapsed / 0.85, currentPerspective);
        }
      }
    } else if (lastMv.is_check && checkStillActive && kingSq) {
      // Highlight checked king and draw red check arrow(s) from true checking piece(s)
      // ONLY during [lastMv.t_end, nextMove.t_start)
      dangerSquares.add(kingSq);
      overlays.setRedCheckSquare(kingSq, 1.0, (t - lastMv.t_end) * 2.4, currentPerspective);
      const checkDrawIn = clamp01((t - lastMv.t_end) / 0.18);
      const to = parseSquare(kingSq);
      for (const attSq of attackers) {
        const f = parseSquare(attSq);
        const df = Math.abs(f.file - to.file);
        const dr = Math.abs(f.rank - to.rank);
        const isKnightArrow = (df === 1 && dr === 2) || (df === 2 && dr === 1);
        overlays.drawArrow(attSq, kingSq, 'red', 0.0, isKnightArrow, currentPerspective, checkDrawIn);
      }
    }
  }

  // 2. Render pre-cue & active move highlights, arrows, ripples
  for (let i = 0; i < moves.length; i++) {
    const mv = moves[i];
    const activeStart = getMoveActiveStart(mv);

    // Pre-cue highlight + arrow before move begins
    if (!mv.is_rewind && t >= mv.t_cue && t < activeStart) {
      const cueAlpha = easeOutCubic((t - mv.t_cue) / Math.max(0.06, activeStart - mv.t_cue));
      const cueDrawIn = clamp01((t - mv.t_cue) / 0.18);
      overlays.setYellowHighlight(mv.to_sq, cueAlpha, currentPerspective);
      overlays.drawArrow(mv.from_sq, mv.to_sq, mv.is_mate ? 'red' : 'white', 0.0, mv.is_knight, currentPerspective, cueDrawIn);
    }

    // Active move highlights + retracting arrow
    if (!mv.is_rewind && t >= activeStart && t < mv.t_end) {
      overlays.setYellowHighlight(mv.from_sq, 0.75, currentPerspective);
      overlays.setYellowHighlight(mv.to_sq, 1.0, currentPerspective);
      let arrowProg = 0.0;
      if (mv.hover_mate && mv.t_hover_start != null) {
        arrowProg = t < mv.t_start ? 0.0 : clamp01((t - mv.t_start) / Math.max(0.05, mv.t_end - mv.t_start));
      } else {
        arrowProg = clamp01((t - mv.t_start) / Math.max(0.05, mv.t_end - mv.t_start));
      }
      const moveDrawIn = clamp01((t - mv.t_cue) / 0.18);
      overlays.drawArrow(mv.from_sq, mv.to_sq, mv.is_mate ? 'red' : 'white', arrowProg, mv.is_knight, currentPerspective, moveDrawIn);
    }

    // Post-landing yellow fade & expanding ripple
    if (!mv.is_rewind && t >= mv.t_end && t < mv.t_end + 0.65) {
      const dt = t - mv.t_end;
      const holdFade = dt < 0.35 ? 1.0 : 1.0 - clamp01((dt - 0.35) / 0.25);
      overlays.setYellowHighlight(mv.from_sq, holdFade * 0.75, currentPerspective);
      overlays.setYellowHighlight(mv.to_sq, holdFade, currentPerspective);
      if (dt < 0.42 && !mv.is_mate) {
        overlays.drawRipple(mv.to_sq, dt / 0.42, currentPerspective);
      }
    }
  }

  // Scripted tactical arrows
  for (const ar of (tl.arrows || [])) {
    if (t >= ar.t_start && t <= ar.t_end) {
      const f = parseSquare(ar.from);
      const to = parseSquare(ar.to);
      const df = Math.abs(f.file - to.file);
      const dr = Math.abs(f.rank - to.rank);
      const isKnightArrow = (df === 1 && dr === 2) || (df === 2 && dr === 1);
      const arDrawIn = clamp01((t - ar.t_start) / 0.18);
      overlays.drawArrow(ar.from, ar.to, ar.color || 'yellow', 0.0, isKnightArrow, currentPerspective, arDrawIn);
    }
  }

  // 3. Collect squares currently being animated so we don't draw static duplicates
  const animatedFromSquares = new Set();
  const extraRookSquares = new Set();

  for (const { mv } of activeMoves) {
    animatedFromSquares.add(mv.from_sq);

    // Check if castling (forward or rewind) so we also animate the rook without static duplication
    if (mv.piece === 'k') {
      const f0 = parseSquare(mv.from_sq);
      const f1 = parseSquare(mv.to_sq);
      if (Math.abs(f1.file - f0.file) === 2) {
        const rankStr = mv.from_sq[1];
        if (mv.is_rewind) {
          const rookFrom = (f0.file > f1.file ? 'f' : 'd') + rankStr;
          extraRookSquares.add(rookFrom);
        } else {
          const rookFrom = (f1.file > f0.file ? 'h' : 'a') + rankStr;
          extraRookSquares.add(rookFrom);
        }
      }
    }
  }

  // 4. Place static pieces from boardMap
  for (const [sq, p] of boardMap.entries()) {
    if (animatedFromSquares.has(sq) || extraRookSquares.has(sq)) continue;

    // If an active capture is past 80% progress, hide victim from static map (it's flying off!)
    let hiddenByCapture = false;
    for (const { mv } of activeMoves) {
      if (!mv.is_rewind && mv.is_capture && mv.to_sq === sq) {
        const moveU = clamp01((t - mv.t_start) / Math.max(0.05, mv.t_end - mv.t_start));
        if (moveU >= 0.78) hiddenByCapture = true;
      }
    }
    if (hiddenByCapture) continue;

    const grp = acquirePiece(p.type, p.color);
    const pos = squareToWorld(sq, currentPerspective);
    grp.position.copy(pos);
    if (p.type === 'n') {
      grp.userData.setKnightYaw(pos.x);
    }

    if (dangerSquares.has(sq)) {
      grp.userData.setDanger(true);
    }

    // Checkmate king 80° tip-over with slight settle bounce (~0.35s)
    if (matedKingSq === sq) {
      applyMatedKingTilt(grp, pos, mateAttackFrom, matedElapsed, matedStandU);
    }
  }

  // 5. Animate active moves (slide, knight hop, castling rook, promotion float-swap, rewind, hover_mate)
  for (const { mv, idx } of activeMoves) {
    const fromPos = squareToWorld(mv.from_sq, currentPerspective);
    const toPos = squareToWorld(mv.to_sq, currentPerspective);

    if (mv.is_rewind) {
      const rawU = clamp01((t - mv.t_start) / Math.max(0.05, mv.t_end - mv.t_start));
      const u = easeInOutCubic(rawU);
      const grp = acquirePiece(mv.piece, mv.color);
      grp.position.lerpVectors(fromPos, toPos, u);
      const peak = mv.is_knight ? 0.80 : 0.20;
      grp.position.y = Math.sin(rawU * Math.PI) * peak;
      if (mv.piece === 'n') {
        grp.userData.setKnightYaw(grp.position.x);
      }

      // Reverse castling rook slide
      if (mv.piece === 'k') {
        const f0 = parseSquare(mv.from_sq);
        const f1 = parseSquare(mv.to_sq);
        if (Math.abs(f1.file - f0.file) === 2) {
          const rankStr = mv.from_sq[1];
          const rookFromSq = (f0.file > f1.file ? 'f' : 'd') + rankStr;
          const rookToSq = (f0.file > f1.file ? 'h' : 'a') + rankStr;
          const rookGrp = acquirePiece('r', mv.color);
          rookGrp.position.lerpVectors(
            squareToWorld(rookFromSq, currentPerspective),
            squareToWorld(rookToSq, currentPerspective),
            u
          );
          rookGrp.position.y = Math.sin(rawU * Math.PI) * 0.16;
        }
      }

      // Elastic scale-pop restore for captured piece (supports regular captures AND en-passant!)
      const step0 = (Array.isArray(mv.rewind_steps) && mv.rewind_steps.length > 0) ? mv.rewind_steps[0] : null;
      const restoredSq = (step0 && step0.restored_sq) ? step0.restored_sq : mv.from_sq;
      const afterMap = fenToBoardMap(mv.fen_after);
      const restored = afterMap.get(restoredSq);
      if (restored) {
        const popU = clamp01((rawU - 0.16) / 0.68);
        if (popU > 0.01) {
          const rPos = squareToWorld(restoredSq, currentPerspective);
          const rGrp = acquirePiece(restored.type, restored.color);
          rGrp.position.copy(rPos);
          rGrp.scale.setScalar(elasticPopScale(popU));
          if (restored.type === 'n') {
            rGrp.userData.setKnightYaw(rPos.x);
          }
          rGrp.userData.setOpacity(easeOutCubic(popU));
        }
      }
      continue;
    }

    // Hover-Mate dramatic sequence
    if (mv.hover_mate && mv.t_hover_start != null) {
      const grp = acquirePiece(mv.promotion || mv.piece, mv.color);
      if (t < mv.t_start) {
        // Glide to target XZ and lift 2.8 squares high, then hover with subtle suspense bob
        const hoverDur = Math.max(0.25, mv.t_start - mv.t_hover_start);
        const riseU = easeOutCubic(clamp01((t - mv.t_hover_start) / Math.min(0.32, hoverDur * 0.45)));
        grp.position.lerpVectors(fromPos, toPos, riseU);
        const bob = Math.sin((t - mv.t_hover_start) * 5.2) * 0.08 * riseU;
        grp.position.y = riseU * 2.8 + bob;
        grp.userData.aoDisc.scale.setScalar(1 + riseU * 0.35);
      } else {
        // Snappy ~0.14s slam straight down
        const slamU = clamp01((t - mv.t_start) / Math.max(0.04, mv.t_end - mv.t_start));
        const slamEase = slamU * slamU * 1.0;
        grp.position.copy(toPos);
        grp.position.y = 2.8 * (1 - slamEase);
      }
      continue;
    }

    // Standard move, knight hop, or pawn promotion float-swap
    const moveU = clamp01((t - mv.t_start) / Math.max(0.05, mv.t_end - mv.t_start));
    const easedU = easeInOutCubic(moveU);

    if (mv.promotion) {
      // Phase 1 (0..0.38): pawn reaches 8th rank; Phase 2 (0.38..0.72): floats +2 sq up & swaps; Phase 3 (0.72..1.0): drops down
      const isSwapped = moveU >= 0.56;
      const grp = acquirePiece(isSwapped ? mv.promotion : mv.piece, mv.color);
      if (moveU < 0.38) {
        const u = easeInOutCubic(moveU / 0.38);
        grp.position.lerpVectors(fromPos, toPos, u);
        grp.position.y = Math.sin(u * Math.PI) * 0.2;
      } else if (moveU < 0.72) {
        const u = (moveU - 0.38) / 0.34;
        grp.position.copy(toPos);
        grp.position.y = Math.sin(u * Math.PI * 0.5) * 2.0;
        grp.rotation.y = u * Math.PI * 2;
      } else {
        const u = (moveU - 0.72) / 0.28;
        grp.position.copy(toPos);
        grp.position.y = 2.0 * (1 - u * u);
      }
    } else {
      const grp = acquirePiece(mv.piece, mv.color);
      grp.position.lerpVectors(fromPos, toPos, easedU);
      const peak = mv.is_knight ? 0.92 : 0.20;
      grp.position.y = Math.sin(moveU * Math.PI) * peak;
      if (mv.piece === 'n') {
        grp.userData.setKnightYaw(grp.position.x);
      }

      // Castling rook slide
      if (mv.piece === 'k') {
        const f0 = parseSquare(mv.from_sq);
        const f1 = parseSquare(mv.to_sq);
        if (Math.abs(f1.file - f0.file) === 2) {
          const rankStr = mv.from_sq[1];
          const rookFromSq = (f1.file > f0.file ? 'h' : 'a') + rankStr;
          const rookToSq = (f1.file > f0.file ? 'f' : 'd') + rankStr;
          const rookGrp = acquirePiece('r', mv.color);
          rookGrp.position.lerpVectors(
            squareToWorld(rookFromSq, currentPerspective),
            squareToWorld(rookToSq, currentPerspective),
            easedU
          );
          rookGrp.position.y = Math.sin(moveU * Math.PI) * 0.16;
        }
      }
    }
  }

  // 6. Animate captured pieces punted & tumbling off the board (~0.32s starting at 80% of move)
  for (let i = 0; i < moves.length; i++) {
    const mv = moves[i];
    if (mv.is_rewind || !mv.is_capture || !mv.captured_piece) continue;
    const contactT = mv.t_start + (mv.t_end - mv.t_start) * 0.78;
    const flyDur = 0.34;
    if (t >= contactT && t < contactT + flyDur) {
      const u = (t - contactT) / flyDur;
      const fromPos = squareToWorld(mv.from_sq, currentPerspective);
      const toPos = squareToWorld(mv.to_sq, currentPerspective);
      const dir = toPos.clone().sub(fromPos);
      dir.y = 0;
      if (dir.lengthSq() < 1e-4) dir.set(1, 0, -1);
      dir.normalize();

      const capColor = mv.captured_color || (mv.color === 'white' ? 'black' : 'white');
      const vGrp = acquirePiece(mv.captured_piece, capColor);
      vGrp.position.copy(toPos);
      vGrp.position.x += dir.x * (u * 5.8);
      vGrp.position.z += dir.z * (u * 5.8);
      // Upward launch arc
      vGrp.position.y = 3.2 * u - 2.6 * u * u + 0.15;
      // Rapid ~540 deg/s tumble
      const spin = u * flyDur * (540 * Math.PI / 180);
      vGrp.rotation.set(spin * 1.1, spin * 0.7, spin * 0.9);
      vGrp.userData.aoDisc.visible = false;
    }
  }

  // 7. Update camera & DOM overlays, then render
  updateCamera(t);
  updateBadges(t);
  updateCaptions(t);
  updateBannerSlot(bannerTopEl, 'top', t);
  updateBannerSlot(bannerBoardEl, 'board', t);
  updateEndcard(t);

  renderer.render(scene, camera);
}

window.loadTimeline = loadTimeline;
window.renderAt = renderAt;

async function init() {
  await preloadPieceModels();
  // Initialize default board once all sculpted STL models are loaded
  rebuildBoard('steel_blue', 'white');
  renderAt(0);
  window.CHESS_READY = true;
}

init().catch((err) => {
  console.error('Failed to initialize chess scene:', err);
});
