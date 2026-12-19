import { initScene } from './scene.js';
import { drawAttitude, drawGauge, drawStick } from './instruments.js';
async function init() {
    const sceneData = await fetch('/api/scene').then(r => r.json());
    const scene = initScene(document.getElementById('viewport'), sceneData);
    const ws = new WebSocket(`ws://${location.host}/ws`);
    // Show IP for Mobile
    document.getElementById('localIP').innerText = `http://${location.hostname}:8765`;
    let input = { lx: 0, ly: 0, rx: 0, ry: 0 };
    // TOUCH CONTROLS
    const setupTouch = (id, knobId, isLeft) => {
        const zone = document.getElementById(id), knob = document.getElementById(knobId);
        zone.addEventListener('touchmove', e => {
            e.preventDefault();
            const t = e.touches[0], r = zone.getBoundingClientRect();
            const x = (t.clientX - r.left - 60)/60, y = (t.clientY - r.top - 60)/60;
            const mx = Math.max(-1, Math.min(1, x)), my = Math.max(-1, Math.min(1, y));
            knob.style.transform = `translate(${mx*30}px, ${my*30}px)`;
            if(isLeft) { input.lx = mx; input.ly = -my; } else { input.rx = mx; input.ry = -my; }
        });
        zone.addEventListener('touchend', () => { 
            knob.style.transform = `translate(0,0)`; 
            if(isLeft) { input.lx = 0; input.ly = 0; } else { input.rx = 0; input.ry = 0; }
        });
    };
    setupTouch('zoneL', 'knobL', true); setupTouch('zoneR', 'knobR', false);
    setInterval(() => {
        if(ws.readyState === 1) ws.send(JSON.stringify({type:'input', data:input}));
    }, 30);
    ws.onmessage = e => {
        const tele = JSON.parse(e.data);
        scene.update(tele);
        document.getElementById('stState').innerText = tele.state;
        document.getElementById('stClock').innerText = tele.t.toFixed(1)+'s';
        drawAttitude(document.getElementById('attitude'), tele.euler[0], tele.euler[1]);
        drawGauge(document.getElementById('gAirspeed'), 'SPD', tele.speed, 0, 10, 'm/s');
        drawGauge(document.getElementById('gAltitude'), 'ALT', tele.pos[2], 0, 10, 'm');
        drawGauge(document.getElementById('gFlap'), 'FLAP', tele.flap.hz, 0, 12, 'Hz');
        drawStick(document.getElementById('stickL'), tele.input.lx, tele.input.ly);
        drawStick(document.getElementById('stickR'), tele.input.rx, tele.input.ry);
    };
    document.getElementById('btnStart').onclick = () => ws.send(JSON.stringify({type:'command', cmd:'start'}));
    document.getElementById('btnReset').onclick = () => ws.send(JSON.stringify({type:'command', cmd:'reset'}));
}
init();
