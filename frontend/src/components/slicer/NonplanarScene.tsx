import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { SURFACE, SURFACE_COLORS, type NonplanarAnalysis } from '../../lib/nonplanarPreview';

/** Drehbare Ansicht des eingefärbten Modells (Z nach oben wie im Slicer). */
export default function NonplanarScene({ analysis, label }: { analysis: NonplanarAnalysis; label: string }) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(analysis.positions, 3));
    const palette = {
      [SURFACE.neutral]: new THREE.Color(SURFACE_COLORS.neutral),
      [SURFACE.good]: new THREE.Color(SURFACE_COLORS.good),
      [SURFACE.blocked]: new THREE.Color(SURFACE_COLORS.blocked),
    };
    const colors = new Float32Array(analysis.positions.length);
    analysis.surface.forEach((kind, triangle) => {
      const color = palette[kind as keyof typeof palette];
      for (let vertex = 0; vertex < 3; vertex++) color.toArray(colors, triangle * 9 + vertex * 3);
    });
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geometry.computeVertexNormals();
    geometry.computeBoundingSphere();
    const sphere = geometry.boundingSphere ?? new THREE.Sphere(new THREE.Vector3(), 50);
    const radius = Math.max(sphere.radius, 1);

    const material = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
    const scene = new THREE.Scene();
    scene.add(new THREE.Mesh(geometry, material));
    scene.add(new THREE.HemisphereLight(0xffffff, 0x667080, 2.2));
    const key = new THREE.DirectionalLight(0xffffff, 1.4);
    key.position.set(radius, -radius * 2, radius * 3);
    scene.add(key);

    const camera = new THREE.PerspectiveCamera(40, 1, radius / 100, radius * 20);
    camera.up.set(0, 0, 1);
    const direction = new THREE.Vector3(0.6, -1, 0.9).normalize();
    camera.position.copy(sphere.center).addScaledVector(direction, radius * 3.2);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(renderer.domElement);

    // Gezeichnet wird nur bei Bedarf: Der Dialog soll auf dem Handy nicht dauernd die Grafik beschäftigen.
    const draw = () => renderer.render(scene, camera);
    const controls = new OrbitControls(camera, renderer.domElement);
    // Mausrad und senkrechtes Wischen gehören dem Dialog, sonst bleibt man beim Scrollen an der Ansicht hängen.
    controls.enableZoom = false;
    controls.enablePan = false;
    renderer.domElement.style.touchAction = 'pan-y';
    controls.target.copy(sphere.center);
    controls.addEventListener('change', draw);
    controls.update();

    const resize = () => {
      const { clientWidth: width, clientHeight: height } = container;
      if (width === 0 || height === 0) return;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height);
      draw();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    resize();

    return () => {
      observer.disconnect();
      controls.dispose();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [analysis]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={label}
      className="h-64 w-full cursor-grab overflow-hidden rounded bg-bambu-dark"
    />
  );
}
