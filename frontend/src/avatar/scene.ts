import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import modelUrl from '../../../avatar/avatar.glb?url';
import { AvatarController } from '../../../avatar/avatar-controller.js';

/** Phase 1 showed that drawing faster than this slows the language model. */
const FRAME_MS = 1000 / 30;

/** Draws the character inside `host`. Look and lighting match avatar/index.html. */
export async function createScene(host: HTMLElement) {
  const renderer = new THREE.WebGLRenderer();
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x14212b);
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

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, target);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(1, 1), 0.3, 0.45, 1.1));
  composer.addPass(new OutputPass());

  const dispose = () => {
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

  let avatar: AvatarController;
  try {
    const { scene: model } = await new GLTFLoader().loadAsync(modelUrl);
    scene.add(model);
    avatar = new AvatarController(model);
  } catch (error) {
    dispose();
    throw error;
  }
  host.append(renderer.domElement);
  resize.observe(host);

  let last = performance.now();
  renderer.setAnimationLoop((now: number) => {
    // The small allowance stops screen timing jitter from skipping an extra frame.
    if (now - last < FRAME_MS - 4 || !host.clientWidth) return;
    avatar.update(Math.min((now - last) / 1000, 0.1));
    voiceLight.intensity = 0.12 * avatar.level;
    last = now;
    orbit.update();
    composer.render();
  });
  return { avatar, dispose };
}
