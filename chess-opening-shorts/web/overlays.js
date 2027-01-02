import * as THREE from 'three';
import { squareToWorld } from './board.js';

const ARROW_COLORS = {
  white: 0xffffff,
  yellow: 0xf6d55c,
  gold: 0xf6d55c,
  red: 0xef4444,
  green: 0x22c55e,
};

const ARROW_OUTLINE_COLOR = 0x181b20;

function makeRedStripeTexture() {
  const size = 128;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#991b1b';
  ctx.fillRect(0, 0, size, size);

  ctx.strokeStyle = '#ef4444';
  ctx.lineWidth = 14;
  for (let d = -size; d < size * 2; d += 28) {
    ctx.beginPath();
    ctx.moveTo(d, 0);
    ctx.lineTo(d + size, size);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * Samples a polyline into an array of 2D points {x, z} and cumulative arc-lengths.
 */
function buildPolylinePath(fromVec, toVec, isKnight) {
  const pts = [];
  if (!isKnight) {
    const steps = 16;
    for (let i = 0; i <= steps; i++) {
      const u = i / steps;
      pts.push(new THREE.Vector2(
        fromVec.x + (toVec.x - fromVec.x) * u,
        fromVec.z + (toVec.z - fromVec.z) * u
      ));
    }
  } else {
    // Knight L-shaped path with rounded 90-degree corner
    const dx = toVec.x - fromVec.x;
    const dz = toVec.z - fromVec.z;
    const corner = Math.abs(dx) > Math.abs(dz)
      ? new THREE.Vector2(toVec.x, fromVec.z)
      : new THREE.Vector2(fromVec.x, toVec.z);

    const p0 = new THREE.Vector2(fromVec.x, fromVec.z);
    const p2 = new THREE.Vector2(toVec.x, toVec.z);
    const dir1 = corner.clone().sub(p0).normalize();
    const dir2 = p2.clone().sub(corner).normalize();
    const r = 0.16;

    const arcStart = corner.clone().sub(dir1.clone().multiplyScalar(r));
    const arcEnd = corner.clone().add(dir2.clone().multiplyScalar(r));

    // First straight leg
    for (let i = 0; i <= 8; i++) {
      pts.push(p0.clone().lerp(arcStart, i / 8));
    }
    // Rounded quadratic corner
    for (let i = 1; i <= 8; i++) {
      const u = i / 8;
      const inv = 1 - u;
      const q = new THREE.Vector2(
        inv * inv * arcStart.x + 2 * inv * u * corner.x + u * u * arcEnd.x,
        inv * inv * arcStart.y + 2 * inv * u * corner.y + u * u * arcEnd.y
      );
      pts.push(q);
    }
    // Second straight leg
    for (let i = 1; i <= 6; i++) {
      pts.push(arcEnd.clone().lerp(p2, i / 6));
    }
  }

  const lens = [0];
  let total = 0;
  for (let i = 1; i < pts.length; i++) {
    total += pts[i].distanceTo(pts[i - 1]);
    lens.push(total);
  }
  return { pts, lens, total };
}

function samplePathAtDist(path, d) {
  const { pts, lens, total } = path;
  const clamped = Math.max(0, Math.min(total, d));
  for (let i = 1; i < lens.length; i++) {
    if (lens[i] >= clamped) {
      const segLen = Math.max(1e-6, lens[i] - lens[i - 1]);
      const u = (clamped - lens[i - 1]) / segLen;
      return pts[i - 1].clone().lerp(pts[i], u);
    }
  }
  return pts[pts.length - 1].clone();
}

function slicePath(path, dStart, dEnd) {
  const out = [];
  if (dEnd <= dStart + 0.01) return out;
  const samples = Math.max(6, Math.ceil((dEnd - dStart) * 14));
  for (let i = 0; i <= samples; i++) {
    const d = dStart + ((dEnd - dStart) * i) / samples;
    out.push(samplePathAtDist(path, d));
  }
  return out;
}

/**
 * Builds a flat 3D ribbon + triangular arrowhead lying in the XZ plane at y = yPos.
 */
function createArrowGeometry(path, dStart, dEnd, shaftHalfW, headHalfW, headLen, yPos) {
  const tipPos = samplePathAtDist(path, dEnd);
  const headBaseD = Math.max(dStart, dEnd - headLen);
  const headBasePos = samplePathAtDist(path, headBaseD);
  const headDir = tipPos.clone().sub(headBasePos);
  if (headDir.lengthSq() < 1e-6) return null;
  headDir.normalize();
  const headPerp = new THREE.Vector2(-headDir.y, headDir.x);

  const positions = [];
  const indices = [];

  // Shaft ribbon up to slightly inside the arrowhead base
  const shaftEndD = Math.max(dStart, headBaseD + 0.02);
  const shaftPts = slicePath(path, dStart, shaftEndD);
  if (shaftPts.length >= 2) {
    for (let i = 0; i < shaftPts.length; i++) {
      const p = shaftPts[i];
      let tangent;
      if (i === 0) tangent = shaftPts[1].clone().sub(p);
      else if (i === shaftPts.length - 1) tangent = p.clone().sub(shaftPts[i - 1]);
      else tangent = shaftPts[i + 1].clone().sub(shaftPts[i - 1]);
      if (tangent.lengthSq() < 1e-8) tangent.set(1, 0);
      tangent.normalize();
      const perp = new THREE.Vector2(-tangent.y, tangent.x);

      const left = p.clone().addScaledVector(perp, shaftHalfW);
      const right = p.clone().addScaledVector(perp, -shaftHalfW);
      positions.push(left.x, yPos, left.y);
      positions.push(right.x, yPos, right.y);

      if (i > 0) {
        const base = (i - 1) * 2;
        indices.push(base, base + 1, base + 2);
        indices.push(base + 1, base + 3, base + 2);
      }
    }
  }

  // Triangular arrowhead
  const vBase = positions.length / 3;
  const hLeft = headBasePos.clone().addScaledVector(headPerp, headHalfW);
  const hRight = headBasePos.clone().addScaledVector(headPerp, -headHalfW);
  positions.push(tipPos.x, yPos, tipPos.y);
  positions.push(hLeft.x, yPos, hLeft.y);
  positions.push(hRight.x, yPos, hRight.y);
  indices.push(vBase, vBase + 1, vBase + 2);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

export class OverlayManager {
  constructor(parent) {
    this.group = new THREE.Group();
    parent.add(this.group);
    this.redStripeTex = makeRedStripeTexture();
    this.squareGeo = new THREE.PlaneGeometry(1.0, 1.0);
    this.squareGeo.rotateX(-Math.PI / 2);
    this._dynamicObjects = [];
  }

  clear() {
    for (const obj of this._dynamicObjects) {
      this.group.remove(obj);
      if (obj.userData.disposeGeo && obj.geometry) obj.geometry.dispose();
      if (obj.userData.disposeMat && obj.material) obj.material.dispose();
    }
    this._dynamicObjects.length = 0;
  }

  _addDynamic(mesh, disposeGeo = true, disposeMat = true) {
    mesh.userData.disposeGeo = disposeGeo;
    mesh.userData.disposeMat = disposeMat;
    this.group.add(mesh);
    this._dynamicObjects.push(mesh);
    return mesh;
  }

  setYellowHighlight(sq, alpha = 1.0, perspective = 'white') {
    if (alpha <= 0.01) return;
    const pos = squareToWorld(sq, perspective);
    const mat = new THREE.MeshBasicMaterial({
      color: 0xf6d55c,
      transparent: true,
      opacity: 0.70 * alpha,
      depthWrite: false,
    });
    const mesh = new THREE.Mesh(this.squareGeo, mat);
    mesh.position.set(pos.x, 0.008, pos.z);
    mesh.renderOrder = 2;
    this._addDynamic(mesh, false, true);
  }

  setRedCheckSquare(sq, alpha = 1.0, pulsePhase = 0.0, perspective = 'white') {
    if (alpha <= 0.01) return;
    const pos = squareToWorld(sq, perspective);

    // 45-degree red diagonal-striped square
    const mat = new THREE.MeshBasicMaterial({
      map: this.redStripeTex,
      transparent: true,
      opacity: 0.88 * alpha,
      depthWrite: false,
    });
    const sqMesh = new THREE.Mesh(this.squareGeo, mat);
    sqMesh.position.set(pos.x, 0.010, pos.z);
    sqMesh.renderOrder = 3;
    this._addDynamic(sqMesh, false, true);

    // Pulsing red circular ring around the king/threatened square
    const pulse = 0.5 + 0.5 * Math.sin(pulsePhase * Math.PI * 2);
    const innerR = 0.44 + pulse * 0.10;
    const outerR = innerR + 0.09;
    const ringGeo = new THREE.RingGeometry(innerR, outerR, 40);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xef4444,
      transparent: true,
      opacity: (0.85 - pulse * 0.25) * alpha,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.position.set(pos.x, 0.014, pos.z);
    ring.renderOrder = 4;
    this._addDynamic(ring, true, true);
  }

  drawArrow(fromSq, toSq, colorName = 'white', progress = 0.0, isKnight = false, perspective = 'white', drawIn = 1.0) {
    if (progress >= 0.96 || drawIn <= 0.02) return;
    const fromVec = squareToWorld(fromSq, perspective);
    const toVec = squareToWorld(toSq, perspective);
    const path = buildPolylinePath(fromVec, toVec, isKnight);
    if (path.total < 0.2) return;

    const startMargin = 0.26;
    const endMargin = 0.24;
    const usableStart = Math.min(startMargin, path.total * 0.22);
    const usableEnd = Math.max(usableStart + 0.18, path.total - endMargin);

    // Animated draw-in from origin toward tip (0 -> 1 over 0.18s)
    const clampedDrawIn = Math.max(0, Math.min(1, drawIn));
    const easedDrawIn = 1 - Math.pow(1 - clampedDrawIn, 3);

    // Retract from tail toward head as piece travels
    const dStart = usableStart + (usableEnd - usableStart) * Math.max(0, Math.min(0.95, progress));
    const dEnd = usableStart + (usableEnd - usableStart) * easedDrawIn;
    const activeLen = dEnd - dStart;
    if (activeLen < 0.14) return;

    const retractAlpha = progress > 0.80 ? Math.max(0, 1 - (progress - 0.80) / 0.16) : 0.96;
    const drawInAlpha = Math.min(1, clampedDrawIn / 0.22);
    const alpha = retractAlpha * drawInAlpha;
    const fillHex = ARROW_COLORS[colorName] ?? ARROW_COLORS.white;

    // Precision sleek vector arrow dimensions:
    // Shaft width 0.095 sq (half = 0.0475), dark outline 0.024 sq, sharp dart head (len 0.28, halfW 0.145)
    const shaftHalfW = 0.0475;
    const outlineW = 0.024;
    const headLen = 0.28;
    const headScale = Math.min(1, activeLen / headLen);
    const headHalfW = 0.145 * headScale;

    // Soft translucent dark drop-shadow mesh floating beneath the arrow
    const shadowGeo = createArrowGeometry(
      path,
      Math.max(0, dStart - outlineW),
      Math.min(path.total, dEnd + 0.052),
      shaftHalfW + outlineW + 0.012,
      headHalfW + 0.042,
      headLen + 0.078,
      0.011
    );
    if (shadowGeo) {
      const shadowMat = new THREE.MeshBasicMaterial({
        color: 0x05070a,
        transparent: true,
        opacity: 0.28 * alpha,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const shadowMesh = new THREE.Mesh(shadowGeo, shadowMat);
      shadowMesh.position.set(0.03, 0, 0.03);
      shadowMesh.renderOrder = 4;
      this._addDynamic(shadowMesh, true, true);
    }

    // Razor-thin crisp dark outline just beneath the fill
    const outlineGeo = createArrowGeometry(
      path,
      Math.max(0, dStart - outlineW),
      Math.min(path.total, dEnd + 0.048),
      shaftHalfW + outlineW,
      headHalfW + 0.036,
      headLen + 0.072,
      0.016
    );
    if (outlineGeo) {
      const outlineMat = new THREE.MeshBasicMaterial({
        color: ARROW_OUTLINE_COLOR,
        transparent: true,
        opacity: alpha,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const outlineMesh = new THREE.Mesh(outlineGeo, outlineMat);
      outlineMesh.renderOrder = 5;
      this._addDynamic(outlineMesh, true, true);
    }

    // Inner colored arrow fill
    const fillGeo = createArrowGeometry(
      path,
      dStart,
      dEnd,
      shaftHalfW,
      headHalfW,
      headLen,
      0.019
    );
    if (fillGeo) {
      const fillMat = new THREE.MeshBasicMaterial({
        color: fillHex,
        transparent: true,
        opacity: alpha,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const fillMesh = new THREE.Mesh(fillGeo, fillMat);
      fillMesh.renderOrder = 6;
      this._addDynamic(fillMesh, true, true);
    }
  }

  drawRipple(sq, u, perspective = 'white') {
    if (u <= 0 || u >= 1) return;
    const pos = squareToWorld(sq, perspective);
    const eased = 1 - Math.pow(1 - u, 2.2);
    const outerR = 0.34 + eased * 0.82;
    const thickness = 0.065 * (1 - u * 0.5);
    const innerR = Math.max(0.01, outerR - thickness);
    const ringGeo = new THREE.RingGeometry(innerR, outerR, 44);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xfff7d6,
      transparent: true,
      opacity: Math.pow(1 - u, 1.5) * 0.72,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.position.set(pos.x, 0.015, pos.z);
    ring.renderOrder = 7;
    this._addDynamic(ring, true, true);
  }

  drawMateShockwave(sq, u, perspective = 'white') {
    if (u <= 0 || u >= 1) return;
    const pos = squareToWorld(sq, perspective);
    const eased = 1 - Math.pow(1 - u, 2.6);

    // Outer bright white shockwave ring expanding ~4.6 squares
    const whiteOuter = 0.45 + eased * 4.25;
    const whiteInner = Math.max(0.05, whiteOuter - (0.18 * (1 - u * 0.45)));
    const whiteGeo = new THREE.RingGeometry(whiteInner, whiteOuter, 64);
    whiteGeo.rotateX(-Math.PI / 2);
    const whiteMat = new THREE.MeshBasicMaterial({
      color: 0xffffff,
      transparent: true,
      opacity: Math.pow(1 - u, 1.25) * 0.92,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const whiteRing = new THREE.Mesh(whiteGeo, whiteMat);
    whiteRing.position.set(pos.x, 0.022, pos.z);
    whiteRing.renderOrder = 8;
    this._addDynamic(whiteRing, true, true);

    // Inner crimson red shockwave ring expanding ~3.4 squares
    const redOuter = 0.30 + eased * 3.15;
    const redInner = Math.max(0.05, redOuter - (0.20 * (1 - u * 0.4)));
    const redGeo = new THREE.RingGeometry(redInner, redOuter, 64);
    redGeo.rotateX(-Math.PI / 2);
    const redMat = new THREE.MeshBasicMaterial({
      color: 0xef4444,
      transparent: true,
      opacity: Math.pow(1 - u, 1.15) * 0.88,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const redRing = new THREE.Mesh(redGeo, redMat);
    redRing.position.set(pos.x, 0.021, pos.z);
    redRing.renderOrder = 8;
    this._addDynamic(redRing, true, true);
  }
}
