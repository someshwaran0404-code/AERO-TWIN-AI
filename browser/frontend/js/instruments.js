export function drawAttitude(cv, pitch, roll) {
  const g = cv.getContext('2d'), w = cv.width, h = cv.height;
  g.clearRect(0, 0, w, h);
  g.save();
  g.translate(w/2, h/2);
  g.rotate(-roll * Math.PI / 180);
  g.translate(0, pitch * 1.8);
  g.fillStyle = '#1e70b8'; g.fillRect(-w, -h*2, w*2, h*2);
  g.fillStyle = '#654321'; g.fillRect(-w, 0, w*2, h*2);
  g.strokeStyle = '#fff'; g.lineWidth = 2;
  g.beginPath(); g.moveTo(-w, 0); g.lineTo(w, 0); g.stroke();
  g.restore();
  g.strokeStyle = '#ffd166'; g.lineWidth = 3;
  g.strokeRect(w/2 - 20, h/2 - 2, 40, 4);
}
export function drawGauge(cv, lbl, val, min, max, unit, col='#39c5ff') {
  const g = cv.getContext('2d'), w = cv.width, h = cv.height;
  g.clearRect(0, 0, w, h);
  const cx = w/2, cy = h/2 + 6, r = Math.min(w, h)/2 - 10;
  const pct = Math.max(0, Math.min(1, (val - min)/(max - min)));
  g.strokeStyle = '#1b2d42'; g.lineWidth = 5;
  g.beginPath(); g.arc(cx, cy, r, 0.75*Math.PI, 2.25*Math.PI); g.stroke();
  g.strokeStyle = col;
  g.beginPath(); g.arc(cx, cy, r, 0.75*Math.PI, (0.75 + pct*1.5)*Math.PI); g.stroke();
  g.fillStyle = '#7e92a6'; g.font = '9px Consolas'; g.textAlign = 'center';
  g.fillText(lbl, cx, 12);
  g.fillStyle = '#d8e6f5'; g.font = 'bold 11px Consolas';
  g.fillText(`${val.toFixed(1)} ${unit}`, cx, cy + 4);
}
export function drawStick(cv, x, y) {
  const g = cv.getContext('2d'), w = cv.width, h = cv.height;
  g.clearRect(0, 0, w, h);
  g.fillStyle = '#0e1724'; g.fillRect(0, 0, w, h);
  g.strokeStyle = '#1b2d42'; g.strokeRect(1, 1, w-2, h-2);
  g.fillStyle = '#39c5ff';
  g.beginPath();
  g.arc(w/2 + x*(w/2 - 10), h/2 - y*(h/2 - 10), 6, 0, Math.PI*2);
  g.fill();
}
