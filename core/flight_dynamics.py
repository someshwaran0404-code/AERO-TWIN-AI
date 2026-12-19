import math
import numpy as np
def q_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)
def quat_to_matrix(q):
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]
    ])
def euler_from_matrix(R):
    st = float(np.clip(-R[2, 0], -1.0, 1.0))
    theta = math.asin(st)
    ct = math.sqrt(max(1.0 - st * st, 1e-12))
    if ct < 1e-6:
        return (theta, 0.0, 0.0)
    psi = math.atan2(-R[1, 0], R[0, 0] / ct)
    phi = math.atan2(R[1, 2], R[1, 1])
    return (theta, phi, psi)
class RigidBody:
    def __init__(self, mass, inertia, pos=(0.0, 0.0, 0.02)):
        self.m = float(mass)
        self.I = np.asarray(inertia, float)
        self.p = np.asarray(pos, float)
        self.q = np.array([1.0, 0.0, 0.0, 0.0])
        self.v = np.zeros(3)
        self.w = np.zeros(3)
    def reset(self):
        self.p = np.array([0.0, 0.0, 0.02])
        self.q = np.array([1.0, 0.0, 0.0, 0.0])
        self.v = np.zeros(3)
        self.w = np.zeros(3)
    def integrate(self, dt, F_world, tau_body):
        self.v += (F_world / self.m) * dt
        self.p += self.v * dt
        self.w += (tau_body / self.I) * dt
        qw, qx, qy, qz = self.q
        dq = (0.0, 0.5 * self.w[0] * dt, 0.5 * self.w[1] * dt, 0.5 * self.w[2] * dt)
        self.q = np.array(q_mul((qw, qx, qy, qz), dq))
        norm = np.linalg.norm(self.q)
        if norm > 1e-12:
            self.q /= norm
