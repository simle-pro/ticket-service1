import * as T from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { Seat } from "../api";

type Point = [number, number, number];
type Snapshot = { seats: Seat[]; selected: number | null; inside: boolean };
type Events = {
  pick: (id: number) => void;
  hover: (id: number | null) => void;
  lost: () => void;
};

const rise = .32;
const pitch = 1.27;
const screenZ = -5.9;
const width = 12.2;
const height = 5.1;
const screenY = 3.85;
const clamp = T.MathUtils.clamp;

function position(id: number): Point {
  const column = (id - 1) % 10;
  const row = Math.floor((id - 1) / 10);
  const x = (column - 4.5) * 1.01 + (column < 5 ? -.63 : .63);
  return [x, row * rise, 1.1 + row * pitch - .013 * x * x];
}

function glowTexture() {
  const surface = document.createElement("canvas");
  surface.width = surface.height = 128;
  const context = surface.getContext("2d")!;
  const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  gradient.addColorStop(0, "#fff");
  gradient.addColorStop(.28, "#ffffff75");
  gradient.addColorStop(1, "#ffffff00");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 128, 128);
  return new T.CanvasTexture(surface);
}

export function createCinema(host: HTMLDivElement, marker: HTMLDivElement, poster: string, initial: Snapshot, events: Events) {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("webgl2", { antialias: true, alpha: false });
  if (!context) throw new Error("WebGL2");
  const renderer = new T.WebGLRenderer({ canvas, context, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.65));
  renderer.setClearColor(0x090a0d);
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(48, 1, .05, 110);
  const rows = Math.max(1, Math.ceil(Math.max(0, ...initial.seats.map(s => s.id)) / 10));
  const last = 1.1 + (rows - 1) * pitch;
  const highest = rise * (rows - 1);
  const surfaces = new Set<T.Material>();
  const shapes = new Set<T.BufferGeometry>();
  const textures = new Set<T.Texture>();
  const instances: T.InstancedMesh[] = [];
  const transform = new T.Object3D();
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let state = initial;
  let frame = 0;
  let stopped = false;
  let hover: number | null = null;
  let yaw = initial.inside ? 0 : .14;
  let tilt = 0;
  let size = { width: 1, height: 1 };
  let lastFrame = 0;

  function batch(shape: T.BufferGeometry, material: T.Material, points: Point[], rotation: Point = [0, 0, 0]) {
    shapes.add(shape);
    surfaces.add(material);
    const mesh = new T.InstancedMesh(shape, material, points.length);
    transform.rotation.set(...rotation);
    points.forEach((point, index) => {
      transform.position.set(...point);
      transform.updateMatrix();
      mesh.setMatrixAt(index, transform.matrix);
    });
    scene.add(mesh);
    instances.push(mesh);
    return mesh;
  }

  function blocks(dim: Point, color: number, points: Point[], lit = true) {
    const material = lit ? new T.MeshLambertMaterial({ color }) : new T.MeshBasicMaterial({ color });
    return batch(new T.BoxGeometry(...dim), material, points);
  }

  const glow = glowTexture();
  textures.add(glow);
  function wash(w: number, h: number, color: number, points: Point[], rotation: Point, opacity: number) {
    const material = new T.MeshBasicMaterial({
      color, map: glow, opacity, transparent: true, depthWrite: false,
      blending: T.AdditiveBlending, side: T.DoubleSide,
    });
    batch(new T.PlaneGeometry(w, h), material, points, rotation);
  }

  scene.add(new T.HemisphereLight(0xffefe3, 0x665668, 1.23));
  const rim = new T.DirectionalLight(0xffdcc4, 2.15);
  rim.position.set(-3, 6, -5);
  scene.add(rim);
  const spill = new T.PointLight(0x89baff, 56, 18, 1.55);
  spill.position.set(0, 4, -3);
  scene.add(spill);
  const fill = new T.DirectionalLight(0xb0c8fb, .85);
  fill.position.set(3, 3, 6);
  scene.add(fill);

  const depth = last + 16;
  const wallMid = screenZ + depth / 2;
  blocks([15.7, .3, depth], 0x19171b, [[0, -.19, wallMid]]);
  blocks([16, 17, .32], 0x14151b, [[0, 7, screenZ - .37]]);
  blocks([12.62, 5.52, .25], 0x030408, [[0, screenY, screenZ - .15]]);
  blocks([12.9, .43, 1.56], 0x222329, [[0, .19, screenZ + .68]]);
  blocks([12.74, .028, .035], 0xff9956, [[0, .24, screenZ + 1.47]], false);
  wash(18, 10, 0xabcbff, [[0, screenY, screenZ - .2]], [0, 0, 0], .49);
  wash(15, 7, 0x839ac9, [[0, .01, -3]], [-Math.PI / 2, 0, 0], .38);

  const screen = new T.MeshBasicMaterial({ color: 0xc1d1e9 });
  batch(new T.PlaneGeometry(width, height), screen, [[0, screenY, screenZ]]);
  const image = new T.TextureLoader().load(poster, loaded => {
    if (stopped) return;
    const aspect = loaded.image.width / loaded.image.height;
    const ratio = width / height;
    loaded.colorSpace = T.SRGBColorSpace;
    loaded.repeat.set(Math.min(1, ratio / aspect), Math.min(1, aspect / ratio));
    loaded.offset.set((1 - loaded.repeat.x) / 2, (1 - loaded.repeat.y) / 2);
    screen.map = loaded;
    screen.color.set(0xffffff);
    screen.needsUpdate = true;
    schedule();
  });
  textures.add(image);

  const slats: Point[] = [];
  const lamps: Point[] = [];
  const washes: Point[] = [];
  const steps: Point[] = [];
  const strips: Point[] = [];
  const aisle: Point[] = [];
  const side = [-1, 1];
  for (const sign of side) {
    blocks([.26, 18, depth], 0x171720, [[sign * 7.66, 7, wallMid]]);
    for (let z = screenZ; z < last + 9; z += .27) slats.push([sign * 7.47, 6, z]);
    for (let z = -4.2; z < last + 6; z += 3.7) {
      const floor = Math.max(0, (z - 1) * rise / pitch);
      lamps.push([sign * 7.37, 2.55 + floor, z]);
      washes.push([sign * 7.33, 2.55 + floor, z]);
    }
  }
  blocks([.12, 14, .16], 0x31262a, slats);
  blocks([.1, 2.55, .056], 0xffb467, lamps, false);
  wash(3.45, 6.5, 0xff6b1c, washes, [0, Math.PI / 2, 0], .64);
  for (let row = 0; row < rows; row++) {
    const y = rise * row;
    const z = 1.1 + row * pitch;
    steps.push([0, y - .19, z]);
    for (const sign of side) {
      strips.push([sign * .54, y + .006, z], [sign * 5.95, y + .006, z]);
      aisle.push([sign * 6.42, y + .008, z - .59]);
    }
    aisle.push([0, y + .008, z - .59]);
  }
  blocks([15.1, .38, pitch], 0x232126, steps);
  blocks([15.1, .38, 8], 0x1a191e, [[0, highest - .19, last + pitch / 2 + 4]]);
  blocks([14.8, .015, .025], 0x6d4537, [[0, highest + .003, last + 1.9]], false);
  blocks([.028, .013, 1.17], 0xc16c36, strips, false);
  blocks([.74, .026, .043], 0xffbf77, aisle, false);
  wash(1.65, .72, 0xff7717, aisle.map(([x,y,z]) => [x,y+.018,z+.08]), [-Math.PI / 2,0,0], .39);

  const centers = initial.seats.map(seat => position(seat.id));
  const fabric: T.InstancedMesh[] = [];
  function chair(dim: Point, offset: Point, radius: number, color?: number, lean = 0) {
    const points: Point[] = centers.map(([x,y,z]) => [x+offset[0], y+offset[1], z+offset[2]]);
    const material = new T.MeshPhongMaterial({ color: color ?? 0xffffff, specular: 0x1d1516, shininess: 19 });
    const shape = new RoundedBoxGeometry(...dim, radius > .07 ? 2 : 1, radius);
    const group = batch(shape, material, points, [lean, 0, 0]);
    if (color === undefined) fabric.push(group);
    return group;
  }
  chair([.53,.41,.53], [0,.21,.06], .048, 0x19191c);
  chair([.79,.21,.76], [0,.49,-.045], .093);
  chair([.8,.84,.23], [0,.87,.317], .108, undefined, .13);
  chair([.71,.29,.255], [0,1.145,.33], .105, undefined, .13);
  chair([.695,.43,.16], [0,.83,.186], .077, undefined, .13);
  for (const sign of side) {
    chair([.124,.36,.66], [sign*.423,.486,0], .045, 0x27242a);
    chair([.14,.105,.75], [sign*.423,.69,-.025], .05, 0x51454a);
    chair([.044,.018,.088], [sign*.423,.75,-.29], .008, 0xb98d5a);
  }
  for (let col = 0; col < 10; col++) {
    const labels: Point[] = [];
    initial.seats.forEach((seat,i) => {
      if ((seat.id - 1) % 10 !== col) return;
      const [x,y,z] = centers[i];
      labels.push([x,y+1.12,z+.475]);
    });
    if (!labels.length) continue;
    const surface = document.createElement("canvas");
    surface.width = 128;
    surface.height = 96;
    const ctx = surface.getContext("2d")!;
    ctx.fillStyle = "#ffe1c1";
    ctx.font = "bold 73px Arial, sans-serif";
    ctx.textBaseline = "middle";
    ctx.textAlign = "center";
    ctx.fillText(String(col + 1),64,51);
    const map = new T.CanvasTexture(surface);
    map.colorSpace = T.SRGBColorSpace;
    textures.add(map);
    const label = new T.MeshBasicMaterial({ map, transparent: true, opacity: .86, depthWrite: false });
    batch(new T.PlaneGeometry(.32,.24),label,labels,[.02,0,0]);
  }
  const hitMaterial = new T.MeshBasicMaterial({ visible: false });
  const hitboxes = [
    batch(new T.BoxGeometry(.83,.84,.235), hitMaterial,
      centers.map(([x,y,z]) => [x,y+.87,z+.317]), [.13,0,0]),
    batch(new T.BoxGeometry(.95,.29,.74), hitMaterial,
      centers.map(([x,y,z]) => [x,y+.53,z-.045])),
  ];
  const look = new T.Vector3();
  const eye = new T.Vector3();
  const rotation = new T.Quaternion();
  const matrix = new T.Matrix4();
  const top = new T.Vector3(0, screenY + height / 2, screenZ);
  const bottom = new T.Vector3(0, highest + .23, last + .58);
  const color = new T.Color();
  const current = initial.seats.map(() => new T.Color());
  const ray = new T.Raycaster();
  const pointer = new T.Vector2();
  const target = new T.Vector3();
  let fov = 50;

  function reframe() {
    if (state.inside && state.selected !== null) {
      const [x,y,z] = position(state.selected);
      eye.set(x,y+1.36,z+.055);
      const left = new T.Vector3(-width / 2,screenY,screenZ).sub(eye).normalize();
      const right = new T.Vector3(width / 2,screenY,screenZ).sub(eye).normalize();
      const half = left.angleTo(right) / 2;
      look.copy(eye).add(left.add(right).normalize());
      look.x += yaw;
      look.y += tilt - .065;
      const edge = Math.min(1, Math.abs(x) / 5) * Math.min(1, 65 / ((z - screenZ) ** 2));
      const tan = Math.max(.485, Math.min(1.72, Math.tan(half) * 1.25 / camera.aspect), height * .65 / (z - screenZ) + edge * .19);
      fov = T.MathUtils.radToDeg(2 * Math.atan(tan));
    } else {
      eye.set(yaw * 8.6, highest + 8.9 + tilt * 12, last + 7.6);
      const a = top.clone().sub(eye).normalize();
      const b = bottom.clone().sub(eye).normalize();
      look.copy(eye).add(a.add(b));
      const range = top.clone().sub(eye).angleTo(bottom.clone().sub(eye)) / 2;
      const nearest = eye.distanceTo(bottom);
      const fit = Math.max(Math.tan(range) / .815, (6.4 + Math.abs(yaw) * 2.1) / nearest / camera.aspect);
      fov = T.MathUtils.radToDeg(2 * Math.atan(fit));
    }
    matrix.lookAt(eye, look, camera.up);
    rotation.setFromRotationMatrix(matrix);
    schedule();
  }

  function schedule() {
    if (!frame && !stopped) frame = requestAnimationFrame(render);
  }

  function render(now: number) {
    frame = 0;
    if (stopped) return;
    const snap = !lastFrame || motion.matches;
    const delta = Math.min(50, now - lastFrame);
    const progress = snap ? 1 : 1 - Math.exp(-delta / 132);
    lastFrame = now;
    camera.position.lerp(eye, progress);
    camera.quaternion.slerp(rotation, progress);
    camera.fov += (fov - camera.fov) * progress;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    let active = camera.position.distanceToSquared(eye) > .00001 || camera.quaternion.angleTo(rotation) > .0002 || Math.abs(fov - camera.fov) > .01;
    let colorsDirty = false;
    state.seats.forEach((seat, i) => {
      const chosen = seat.id === state.selected;
      const tint = seat.status !== "free" ? 0x42434c : chosen ? 0xff6025 : hover === seat.id ? 0xff9163 : 0xab2731;
      color.setHex(tint);
      if (current[i].equals(color) && !snap) return;
      current[i].lerp(color, snap ? 1 : Math.min(1, progress * 2));
      if (Math.abs(color.r-current[i].r)+Math.abs(color.g-current[i].g)+Math.abs(color.b-current[i].b) < .002) current[i].copy(color);
      else active = true;
      for (const group of fabric) group.setColorAt(i, current[i]);
      colorsDirty = true;
    });
    if (colorsDirty) for (const group of fabric) group.instanceColor!.needsUpdate = true;
    const id = hover ?? state.selected;
    marker.hidden = state.inside || id === null;
    if (id !== null && !state.inside) {
      const [x,y,z] = position(id);
      target.set(x,y+1.34,z+.3).project(camera);
      const left = clamp((target.x + 1) * size.width / 2, 73, size.width - 73);
      const up = (1 - target.y) * size.height / 2 - 5;
      marker.style.transform = `translate3d(${left}px, ${up}px, 0) translate(-50%, -100%)`;
    }
    renderer.render(scene, camera);
    if (active) schedule();
  }

  function resize() {
    size = { width: Math.max(1,host.clientWidth), height: Math.max(1,host.clientHeight) };
    renderer.setSize(size.width, size.height, false);
    camera.aspect = size.width / size.height;
    reframe();
  }

  function pick(event: PointerEvent) {
    const box = canvas.getBoundingClientRect();
    pointer.set((event.clientX - box.left) / box.width * 2 - 1, 1 - (event.clientY - box.top) / box.height * 2);
    ray.setFromCamera(pointer,camera);
    const index = ray.intersectObjects(hitboxes, false)[0]?.instanceId;
    return index === undefined ? null : state.seats[index];
  }

  function focus(seat: Seat | null) {
    hover = seat?.id ?? null;
    events.hover(hover);
    canvas.style.cursor = !seat ? "grab" : seat.status === "free" ? "pointer" : "not-allowed";
    schedule();
  }

  let down: { x: number; y: number; yaw: number; tilt: number; moved: boolean } | null = null;
  canvas.onpointerdown = e => {
    if (!e.isPrimary || e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    down = { x: e.clientX, y: e.clientY, yaw, tilt, moved: false };
  };
  canvas.onpointermove = e => {
    if (!e.isPrimary) return;
    if (!down) {
      if (!state.inside && e.pointerType === "mouse") focus(pick(e));
      return;
    }
    const dx = e.clientX - down.x;
    const dy = e.clientY - down.y;
    if (!down.moved && Math.hypot(dx,dy) < 5) return;
    down.moved = true;
    focus(null);
    canvas.style.cursor = "grabbing";
    yaw = clamp(down.yaw - dx / size.width * 1.55, -.62, .62);
    tilt = clamp(down.tilt + dy / size.height * .8, -.21, .29);
    reframe();
  };
  canvas.onpointerup = e => {
    if (!down || !e.isPrimary) return;
    const click = !down.moved && !state.inside;
    down = null;
    const seat = click ? pick(e) : null;
    focus(seat);
    if (seat?.status === "free") events.pick(seat.id);
  };
  canvas.onpointercancel = () => { down = null; focus(null); };
  canvas.onpointerleave = () => { if (!down) focus(null); };
  canvas.addEventListener("webglcontextlost", events.lost);
  const observer = new ResizeObserver(resize);
  host.append(canvas);
  observer.observe(host);
  resize();

  return {
    update(next: Snapshot) {
      if (state.inside !== next.inside || next.selected !== state.selected) {
        if (state.inside !== next.inside) {
          yaw = 0;
          tilt = 0;
        }
        focus(null);
      }
      state = next;
      reframe();
    },
    reset() {
      yaw = tilt = 0;
      reframe();
    },
    dispose() {
      stopped = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      canvas.removeEventListener("webglcontextlost", events.lost);
      canvas.remove();
      for (const mesh of instances) mesh.dispose();
      for (const shape of shapes) shape.dispose();
      for (const surface of surfaces) surface.dispose();
      for (const texture of textures) texture.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}
