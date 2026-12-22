import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import firstModel from '../../../avatar/avatar.glb?url';
import { AvatarController } from '../../../avatar/avatar-controller.js';
import type { Character } from '../routine/types';

// These two are not in the repository. Without them the page shows the first character.
const people = import.meta.glob<string>('../../../avatar/people/*.glb', { query: '?url', import: 'default', eager: true });
const LOOKS: Record<Character, { model: string; inner: string; outer: string }> = {
  woman: { model: people['../../../avatar/people/woman.glb'] ?? firstModel, inner: '#ff9cc6', outer: '#c23a78' },
  man: { model: people['../../../avatar/people/man.glb'] ?? firstModel, inner: '#4f9df0', outer: '#0f3f8c' },
};

/** Phase 1 showed that drawing faster than this slows the language model. */
const FRAME_MS = 1000 / 30;

function backdrop(inner: string, outer: string) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 256;
  const pen = canvas.getContext('2d')!;
  const fill = pen.createRadialGradient(128, 110, 10, 128, 128, 180);
  fill.addColorStop(0, inner);
  fill.addColorStop(1, outer);
  pen.fillStyle = fill;
  pen.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

/** Frees everything a model holds. three.js keeps it in memory otherwise. */
function free(model: THREE.Object3D) {
  model.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    o.geometry.dispose();
    for (const material of [o.material].flat()) {
      for (const value of Object.values(material)) {
        if (!(value instanceof THREE.Texture)) continue;
        value.dispose();
        if (value.image instanceof ImageBitmap) value.image.close();
      }
      material.dispose();
    }
  });
}

/** Draws one character at a time inside `host`. */
export function createScene(host: HTMLElement) {
  const renderer = new THREE.WebGLRenderer();
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.38;
  const light = (color: number, intensity: number, x: number, y: number, z: number) => {
    const l = new THREE.DirectionalLight(color, intensity);
    l.position.set(x, y, z);
    scene.add(l);
  };
  light(0xfff1e4, 1.5, -0.6, 1, 1.4);
  light(0x7fd0ff, 1, 1.3, 0.5, -0.9);
  light(0x7fd0ff, 0.9, -1.3, 0.5, -0.9);

  const voiceLight = new THREE.PointLight(0x38d6ff, 0, 1.5);
  voiceLight.position.set(0, 0.12, 0.32);
  scene.add(voiceLight);

  const camera = new THREE.PerspectiveCamera(24, 1, 0.05, 10);
  camera.position.set(0.25, 0.33, 1.7);
  const orbit = new OrbitControls(camera, renderer.domElement);
  orbit.target.set(0, 0.265, 0);
  orbit.enablePan = false;
  orbit.enableDamping = true;
  orbit.minDistance = 0.6;
  orbit.maxDistance = 3.5;
  orbit.maxPolarAngle = 1.75;
  // The models were made from front views, so the sides and back are guesses.
  orbit.maxAzimuthAngle = Math.PI / 4;
  orbit.minAzimuthAngle = -Math.PI / 4;

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, target);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(1, 1), 0.3, 0.45, 1.1));
  composer.addPass(new OutputPass());

  let avatar: AvatarController | null = null;
  let model: THREE.Object3D | null = null;
  let latest = 0;
  const clear = () => {
    avatar?.disconnect();
    avatar = null;
    if (!model) return;
    scene.remove(model);
    free(model);
    model = null;
  };
  /** Swaps the character. Returns null if another swap started meanwhile. The old one goes first, so two are never in memory. */
  const show = async (character: Character) => {
    const mine = ++latest;
    const look = LOOKS[character];
    clear();
    (scene.background as THREE.Texture | null)?.dispose();
    scene.background = backdrop(look.inner, look.outer);
    const { scene: loaded } = await new GLTFLoader().loadAsync(look.model);
    if (mine !== latest) {
      free(loaded);
      return null;
    }
    model = loaded;
    scene.add(loaded);
    avatar = new AvatarController(loaded);
    return avatar;
  };

  const dispose = () => {
    latest = -1;
    clear();
    (scene.background as THREE.Texture | null)?.dispose();
    renderer.setAnimationLoop(null);
    resize.disconnect();
    orbit.dispose();
    composer.dispose();
    pmrem.dispose();
    renderer.dispose();
    renderer.domElement.remove();
  };
  const resize = new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = host;
    if (!w || !h) return;
    renderer.setSize(w, h);
    composer.setSize(w, h);
    camera.aspect = w / h;
    camera.position.sub(orbit.target).setLength(Math.max(1.6, 1.1 / camera.aspect)).add(orbit.target);
    camera.updateProjectionMatrix();
  });

  host.append(renderer.domElement);
  resize.observe(host);

  let last = performance.now();
  renderer.setAnimationLoop((now: number) => {
    // The small allowance stops screen timing jitter from skipping an extra frame.
    if (now - last < FRAME_MS - 4 || !host.clientWidth) return;
    avatar?.update(Math.min((now - last) / 1000, 0.1));
    voiceLight.intensity = 0.12 * (avatar?.level ?? 0);
    last = now;
    orbit.update();
    composer.render();
  });
  return { show, dispose };
}
