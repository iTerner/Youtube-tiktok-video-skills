import * as THREE from 'three';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js';

const MODEL_FILES = {
  p: './models/pawn.stl',
  r: './models/rook.stl',
  n: './models/knight.stl',
  b: './models/bishop.stl',
  q: './models/queen.stl',
  k: './models/king.stl',
};

const TARGET_HEIGHTS = {
  p: 1.02,
  r: 1.20,
  n: 1.36,
  b: 1.48,
  q: 1.68,
  k: 1.90,
};

// Base yaw offset (radians) applied to the normalized knight STL so its snout faces -Z (opponent in white view).
// Verified against clarkerubber/Staunton-Pieces Knight.STL (after Z-up -> Y-up rotateX(-PI/2), snout faces -Z).
const KNIGHT_STL_BASE_YAW = 0;
const KNIGHT_PROFILE_TURN = (35 * Math.PI) / 180;

let sharedMaterials = null;
let sharedAoTexture = null;
const geometryCache = new Map();
let preloadPromise = null;

function getMaterials() {
  if (sharedMaterials) return sharedMaterials;

  const white = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#e4dccb'),
    roughness: 0.34,
    metalness: 0.02,
    clearcoat: 0.28,
    clearcoatRoughness: 0.26,
    reflectivity: 0.50,
  });

  const black = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#1b1d22'),
    roughness: 0.24,
    metalness: 0.05,
    clearcoat: 0.50,
    clearcoatRoughness: 0.18,
    reflectivity: 0.70,
  });

  const danger = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#d92626'),
    emissive: new THREE.Color('#550808'),
    emissiveIntensity: 0.55,
    roughness: 0.24,
    metalness: 0.04,
    clearcoat: 0.60,
    clearcoatRoughness: 0.15,
    reflectivity: 0.75,
  });

  sharedMaterials = { white, black, danger };
  return sharedMaterials;
}

function getContactAoTexture() {
  if (sharedAoTexture) return sharedAoTexture;
  const size = 128;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const cx = size / 2;
  const grad = ctx.createRadialGradient(cx, cx, size * 0.12, cx, cx, size * 0.5);
  grad.addColorStop(0.0, 'rgba(0, 0, 0, 0.58)');
  grad.addColorStop(0.58, 'rgba(0, 0, 0, 0.36)');
  grad.addColorStop(0.82, 'rgba(0, 0, 0, 0.12)');
  grad.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  sharedAoTexture = new THREE.CanvasTexture(canvas);
  return sharedAoTexture;
}

function normalizeStlGeometry(rawGeom, pieceKey) {
  const geom = rawGeom;
  geom.computeBoundingBox();
  const initialSize = new THREE.Vector3();
  geom.boundingBox.getSize(initialSize);

  // Detect Z-up CAD models and rotate to Three.js Y-up
  if (initialSize.z > initialSize.y * 1.15) {
    geom.rotateX(-Math.PI / 2);
  }

  // Apply base yaw to knight so default snout points toward -Z
  if (pieceKey === 'n' && KNIGHT_STL_BASE_YAW !== 0) {
    geom.rotateY(KNIGHT_STL_BASE_YAW);
  }

  geom.computeBoundingBox();
  const box = geom.boundingBox;
  const center = new THREE.Vector3();
  const size = new THREE.Vector3();
  box.getCenter(center);
  box.getSize(size);

  // Center X/Z to 0 and sit base flush at y = 0
  geom.translate(-center.x, -box.min.y, -center.z);

  // Uniformly scale to exact tournament height
  const targetH = TARGET_HEIGHTS[pieceKey] || 1.2;
  const scale = size.y > 1e-6 ? targetH / size.y : 1.0;
  geom.scale(scale, scale, scale);

  // Merge duplicate STL triangle vertices so computeVertexNormals() yields smooth studio shading
  geom.deleteAttribute('normal');
  const smoothGeom = mergeVertices(geom, 1e-4);
  smoothGeom.computeVertexNormals();
  smoothGeom.computeBoundingSphere();
  return smoothGeom;
}

/**
 * Asynchronously loads and normalizes all 6 MIT-licensed sculpted Staunton STL meshes.
 */
export async function preloadPieceModels() {
  if (preloadPromise) return preloadPromise;

  const loader = new STLLoader();
  const entries = Object.entries(MODEL_FILES);

  preloadPromise = Promise.all(
    entries.map(async ([key, url]) => {
      if (geometryCache.has(key)) return;
      const geom = await loader.loadAsync(url);
      const normalized = normalizeStlGeometry(geom, key);
      geometryCache.set(key, normalized);
    })
  );

  return preloadPromise;
}

/**
 * Creates a tournament sculpted Staunton 3D chess piece group with PBR materials,
 * contact AO disc, 3/4 knight profile orientation, and dynamic danger/opacity helpers.
 */
export function createPieceMesh(type, color, perspective = 'white') {
  const key = type.toLowerCase();
  const geom = geometryCache.get(key);
  if (!geom) {
    throw new Error(`Piece model "${key}" not loaded. Await preloadPieceModels() first.`);
  }

  const mats = getMaterials();
  const baseMat = color === 'white' ? mats.white : mats.black;
  const group = new THREE.Group();

  const meshContainer = new THREE.Group();
  const mesh = new THREE.Mesh(geom, baseMat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  meshContainer.add(mesh);
  const bodyMeshes = [mesh];

  const facesNegZ =
    (perspective === 'white' && color === 'white') ||
    (perspective === 'black' && color === 'black');

  function applyKnightYaw(worldX = 0) {
    if (key !== 'n') return;
    // Face opponent AND rotate ±35° toward board center so the sculpted horse profile is always visible
    const baseYaw = facesNegZ ? 0 : Math.PI;
    const towardCenterSign = worldX < 0
      ? (facesNegZ ? -1 : 1)
      : (facesNegZ ? 1 : -1);
    meshContainer.rotation.y = baseYaw + towardCenterSign * KNIGHT_PROFILE_TURN;
  }

  if (key === 'n') {
    applyKnightYaw(0);
  }

  group.add(meshContainer);

  // Soft contact Ambient Occlusion disc right beneath piece base
  const aoRadius = (key === 'k' || key === 'q') ? 0.48 : 0.43;
  const aoGeo = new THREE.CircleGeometry(aoRadius, 28);
  aoGeo.rotateX(-Math.PI / 2);
  const aoMat = new THREE.MeshBasicMaterial({
    map: getContactAoTexture(),
    transparent: true,
    opacity: 0.88,
    depthWrite: false,
  });
  const aoDisc = new THREE.Mesh(aoGeo, aoMat);
  aoDisc.position.y = 0.005;
  aoDisc.renderOrder = 1;
  group.add(aoDisc);

  let isDanger = false;
  let currentOpacity = 1.0;

  group.userData = {
    type: key,
    color,
    meshContainer,
    bodyMeshes,
    aoDisc,
    setKnightYaw: applyKnightYaw,
    setDanger(flag) {
      if (isDanger === flag) return;
      isDanger = flag;
      for (const m of bodyMeshes) {
        m.material = flag ? mats.danger : baseMat;
      }
    },
    setOpacity(alpha) {
      const clamped = Math.max(0, Math.min(1, alpha));
      if (Math.abs(clamped - currentOpacity) < 0.005) return;
      currentOpacity = clamped;
      aoMat.opacity = 0.88 * clamped;
      if (clamped >= 0.995) {
        for (const m of bodyMeshes) {
          if (m.userData.fadeMat) {
            m.material = isDanger ? mats.danger : baseMat;
          }
        }
      } else {
        for (const m of bodyMeshes) {
          if (!m.userData.fadeMat) {
            m.userData.fadeMat = baseMat.clone();
            m.userData.fadeMat.transparent = true;
          }
          m.userData.fadeMat.opacity = clamped;
          m.material = m.userData.fadeMat;
        }
      }
    },
  };

  return group;
}
