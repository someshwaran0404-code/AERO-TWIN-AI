import * as THREE from 'three';
export function initScene(container, cfg) {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x87ceeb);
    const camera = new THREE.PerspectiveCamera(50, container.clientWidth / container.clientHeight, 0.1, 1000);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    container.appendChild(renderer.domElement);
    const light = new THREE.DirectionalLight(0xffffff, 1.5);
    light.position.set(10, 10, 10);
    scene.add(light, new THREE.AmbientLight(0xffffff, 0.5));
    const ground = new THREE.GridHelper(200, 40, 0x006400, 0x228b22);
    ground.rotation.x = Math.PI/2;
    scene.add(ground);
    // BIO-INSPIRED BUTTERFLY
    const group = new THREE.Group();
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.01, 0.05, 4, 8), new THREE.MeshStandardMaterial({color: 0x111111}));
    body.rotation.x = Math.PI/2;
    group.add(body);
    const wingGeo = new THREE.PlaneGeometry(0.25, 0.15);
    wingGeo.translate(0.125, 0, 0);
    const wingMat = new THREE.MeshStandardMaterial({color: 0x00aaff, side: THREE.DoubleSide, transparent: true, opacity: 0.7});
    const wingL = new THREE.Mesh(wingGeo, wingMat);
    const wingR = new THREE.Mesh(wingGeo, wingMat);
    group.add(wingL, wingR);
    scene.add(group);
    camera.position.set(0, -1, 0.5);
    return {
        update(tele) {
            group.position.set(tele.pos[0], tele.pos[1], tele.pos[2]);
            group.quaternion.set(tele.quat[1], tele.quat[2], tele.quat[3], tele.quat[0]);
            wingL.rotation.y = Math.PI + (tele.flap.left_deg * Math.PI/180);
            wingR.rotation.y = -(tele.flap.right_deg * Math.PI/180);
            camera.position.set(tele.pos[0], tele.pos[1] - 1.5, tele.pos[2] + 0.8);
            camera.lookAt(group.position);
        }
    };
}
