import * as THREE from 'three';
import { getTheme, makeBackdropTexture, makeBrushedSquareTexture, makeLightSquareTexture } from './themes.js';

export function parseSquare(sq) {
  const file = sq.charCodeAt(0) - 97; // 'a' -> 0 .. 'h' -> 7
  const rank = parseInt(sq[1], 10) - 1; // '1' -> 0 .. '8' -> 7
  return { file, rank };
}

export function squareToWorld(sq, perspective = 'white') {
  const { file, rank } = parseSquare(sq);
  if (perspective === 'black') {
    return new THREE.Vector3(3.5 - file, 0, rank - 3.5);
  }
  return new THREE.Vector3(file - 3.5, 0, 3.5 - rank);
}

function makeCoordinateStripTexture(labels, isHorizontal) {
  const cellPx = 160;
  const stripThick = 80; // matches 0.50 world-unit rim strip vs 1.00 square width (exact 1:1 aspect)
  const w = isHorizontal ? cellPx * 8 : stripThick;
  const h = isHorizontal ? stripThick : cellPx * 8;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, w, h);

  ctx.fillStyle = 'rgba(255, 255, 255, 0.92)';
  ctx.font = '800 48px "Montserrat", "Segoe UI", Arial, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';

  for (let i = 0; i < 8; i++) {
    const cx = isHorizontal ? (i + 0.5) * cellPx : stripThick * 0.5;
    const cy = isHorizontal ? stripThick * 0.5 : (i + 0.5) * cellPx;
    ctx.fillText(labels[i], cx, cy);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

function makeWoodFrameTexture(hexColor) {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = hexColor;
  ctx.fillRect(0, 0, size, size);

  // Subtle wood grain streaks
  for (let y = 0; y < size; y += 2) {
    const shade = Math.sin(y * 0.14) * 10 + Math.cos(y * 0.37) * 5;
    ctx.fillStyle = shade > 0
      ? `rgba(255, 225, 195, ${Math.abs(shade) * 0.004})`
      : `rgba(0, 0, 0, ${Math.abs(shade) * 0.007})`;
    ctx.fillRect(0, y, size, 2);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

/**
 * Builds the 3D beveled chessboard slab (9.1 x 9.1 x 0.35), 64 squares (1.0 x 1.0),
 * coordinate rim labels, matte tabletop, and color-matched vertical studio backdrop wall.
 */
export function createBoard(themeName = 'steel_blue', perspective = 'white') {
  const theme = getTheme(themeName);
  const group = new THREE.Group();

  // 1. Beveled outer board slab (9.1 x 9.1 x 0.35, top at y = -0.002)
  const slabSize = 9.1;
  const bevel = 0.08;
  const half = slabSize / 2 - bevel;
  const frameShape = new THREE.Shape();
  frameShape.moveTo(-half, -half);
  frameShape.lineTo(half, -half);
  frameShape.lineTo(half, half);
  frameShape.lineTo(-half, half);
  frameShape.closePath();

  const slabGeo = new THREE.ExtrudeGeometry(frameShape, {
    depth: 0.25,
    bevelEnabled: true,
    bevelThickness: 0.05,
    bevelSize: bevel,
    bevelSegments: 3,
  });
  // Extrude is along +Z; rotate so top bevel sits at y = -0.002 and bottom at y = -0.352
  slabGeo.rotateX(Math.PI / 2);
  slabGeo.translate(0, -0.052, 0);

  const frameMat = new THREE.MeshStandardMaterial({
    color: theme.frameWood ? 0xffffff : new THREE.Color(theme.frame),
    map: theme.frameWood ? makeWoodFrameTexture(theme.frame) : null,
    roughness: theme.frameWood ? 0.55 : 0.62,
    metalness: 0.06,
  });

  const slabMesh = new THREE.Mesh(slabGeo, frameMat);
  slabMesh.castShadow = true;
  slabMesh.receiveShadow = true;
  group.add(slabMesh);

  // Subtle recessed inner lip around the 8x8 playing field
  const innerLipGeo = new THREE.BoxGeometry(8.06, 0.012, 8.06);
  const innerLipMat = new THREE.MeshStandardMaterial({
    color: 0x111111,
    roughness: 0.8,
    metalness: 0.05,
  });
  const innerLip = new THREE.Mesh(innerLipGeo, innerLipMat);
  innerLip.position.y = -0.007;
  innerLip.receiveShadow = true;
  group.add(innerLip);

  // 2. 64 squares (1.0 x 1.0 each, top surface at y = 0)
  const lightMat = new THREE.MeshStandardMaterial({
    map: makeLightSquareTexture(theme.light),
    roughness: 0.52,
    metalness: 0.02,
  });
  const darkMat = new THREE.MeshStandardMaterial({
    map: makeBrushedSquareTexture(theme.dark),
    roughness: 0.48,
    metalness: 0.04,
  });

  const sqGeo = new THREE.PlaneGeometry(1.0, 1.0);
  sqGeo.rotateX(-Math.PI / 2);

  for (let file = 0; file < 8; file++) {
    for (let rank = 0; rank < 8; rank++) {
      const isDark = (file + rank) % 2 === 0;
      const sqMesh = new THREE.Mesh(sqGeo, isDark ? darkMat : lightMat);
      const x = perspective === 'black' ? 3.5 - file : file - 3.5;
      const z = perspective === 'black' ? rank - 3.5 : 3.5 - rank;
      sqMesh.position.set(x, 0, z);
      sqMesh.receiveShadow = true;
      group.add(sqMesh);
    }
  }

  // 3. Crisp uppercase white coordinates on the bottom & left frame rims
  const files = perspective === 'black'
    ? ['H', 'G', 'F', 'E', 'D', 'C', 'B', 'A']
    : ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
  const ranks = perspective === 'black'
    ? ['1', '2', '3', '4', '5', '6', '7', '8']
    : ['8', '7', '6', '5', '4', '3', '2', '1'];

  const fileTex = makeCoordinateStripTexture(files, true);
  const fileStrip = new THREE.Mesh(
    new THREE.PlaneGeometry(8.0, 0.50),
    new THREE.MeshBasicMaterial({ map: fileTex, transparent: true, depthWrite: false })
  );
  fileStrip.rotation.x = -Math.PI / 2;
  fileStrip.position.set(0, 0.004, 4.27);
  group.add(fileStrip);

  const rankTex = makeCoordinateStripTexture(ranks, false);
  const rankStrip = new THREE.Mesh(
    new THREE.PlaneGeometry(0.50, 8.0),
    new THREE.MeshBasicMaterial({ map: rankTex, transparent: true, depthWrite: false })
  );
  rankStrip.rotation.x = -Math.PI / 2;
  rankStrip.position.set(-4.27, 0.004, 0);
  group.add(rankStrip);

  // 4. Matte dark tabletop plane (40 x 40 at y = -0.352)
  const tableGeo = new THREE.PlaneGeometry(44, 44);
  tableGeo.rotateX(-Math.PI / 2);
  const tableMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(theme.table),
    roughness: 0.92,
    metalness: 0.02,
  });
  const tableMesh = new THREE.Mesh(tableGeo, tableMat);
  tableMesh.position.y = -0.352;
  tableMesh.receiveShadow = true;
  group.add(tableMesh);

  // 5. Color-matched vertical studio backdrop wall behind the table
  const wallGeo = new THREE.PlaneGeometry(48, 36);
  const wallMat = new THREE.MeshStandardMaterial({
    map: makeBackdropTexture(theme.wall, theme.wallTop),
    roughness: 0.96,
    metalness: 0.0,
  });
  const wallMesh = new THREE.Mesh(wallGeo, wallMat);
  wallMesh.position.set(0, 14.5, -6.2);
  wallMesh.receiveShadow = false;
  group.add(wallMesh);

  return group;
}
