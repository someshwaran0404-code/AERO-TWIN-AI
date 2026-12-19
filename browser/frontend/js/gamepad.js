export class GamepadInput {
  constructor(sendCb) {
    this.send = sendCb;
    this.sticks = { lx: 0, ly: 0, rx: 0, ry: 0 };
    this.btns = [false, false, false];
    this.name = "Keyboard / Touch";
    this.keys = new Set();
    // Keyboard bindings
    window.addEventListener('keydown', e => {
      this.keys.add(e.code);
      if (e.code === 'Space') this.send({ type: 'command', cmd: 'start' });
      if (e.code === 'KeyB') this.send({ type: 'command', cmd: 'reset' });
      if (e.code === 'KeyE') this.send({ type: 'command', cmd: 'estop' });
    });
    window.addEventListener('keyup', e => this.keys.delete(e.code));
    // Mobile Virtual Touch Setup
    this.initTouchJoystick('touchZoneL', 'touchKnobL', (x, y) => { this.sticks.lx = x; this.sticks.ly = -y; });
    this.initTouchJoystick('touchZoneR', 'touchKnobR', (x, y) => { this.sticks.rx = x; this.sticks.ry = -y; });
    setInterval(() => this.poll(), 20);
  }
  initTouchJoystick(zoneId, knobId, onMove) {
    const zone = document.getElementById(zoneId);
    const knob = document.getElementById(knobId);
    if (!zone || !knob) return;
    let touchId = null;
    const maxR = 40;
    const move = (cx, cy) => {
      const rect = zone.getBoundingClientRect();
      const zx = rect.left + rect.width / 2;
      const zy = rect.top + rect.height / 2;
      let dx = cx - zx;
      let dy = cy - zy;
      const dist = Math.hypot(dx, dy);
      if (dist > maxR) {
        dx = (dx / dist) * maxR;
        dy = (dy / dist) * maxR;
      }
      knob.style.transform = `translate(${dx}px, ${dy}px)`;
      onMove(dx / maxR, dy / maxR);
    };
    const reset = () => {
      knob.style.transform = `translate(0px, 0px)`;
      onMove(0, 0);
      touchId = null;
    };
    zone.addEventListener('touchstart', e => {
      if (touchId === null && e.changedTouches.length > 0) {
        touchId = e.changedTouches[0].identifier;
        move(e.changedTouches[0].clientX, e.changedTouches[0].clientY);
      }
    }, { passive: false });
    zone.addEventListener('touchmove', e => {
      for (const t of e.changedTouches) {
        if (t.identifier === touchId) {
          move(t.clientX, t.clientY);
          e.preventDefault();
        }
      }
    }, { passive: false });
    zone.addEventListener('touchend', e => {
      for (const t of e.changedTouches) {
        if (t.identifier === touchId) reset();
      }
    });
  }
  poll() {
    let gp = null;
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    for (const p of pads) if (p && p.connected) { gp = p; break; }
    if (gp) {
      this.name = gp.id.substring(0, 18);
      const ax = i => gp.axes[i] || 0;
      this.sticks.lx = ax(0);
      this.sticks.ly = -ax(1);
      this.sticks.rx = gp.axes[2] || 0;
      this.sticks.ry = -(gp.axes[3] || 0);
      this.btns = [Boolean(gp.buttons[0]?.pressed), Boolean(gp.buttons[1]?.pressed), Boolean(gp.buttons[2]?.pressed)];
    } else {
      const k = this.keys;
      if (k.size > 0) {
        this.sticks.lx = (k.has('KeyD') ? 1 : 0) - (k.has('KeyA') ? 1 : 0);
        this.sticks.ly = (k.has('KeyW') ? 1 : 0) - (k.has('KeyS') ? 1 : 0);
        this.sticks.rx = (k.has('ArrowRight') ? 1 : 0) - (k.has('ArrowLeft') ? 1 : 0);
        this.sticks.ry = (k.has('ArrowDown') ? 1 : 0) - (k.has('ArrowUp') ? 1 : 0);
      }
    }
    this.send({
      type: 'input',
      data: { ...this.sticks, btn_start: this.btns[0], btn_reset: this.btns[1], btn_estop: this.btns[2] }
    });
  }
}
