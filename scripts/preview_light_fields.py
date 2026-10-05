"""Generate full preview suite using pure 2D rounded-track Gaussian clouds."""
import os
import math
import numpy as np
from PIL import Image

W, H = 512, 288
W_full, H_full = 1536, 864

d_inward = 42.0
r_corner = 50.0

x_min = d_inward + r_corner
x_max = W - d_inward - r_corner
y_min = d_inward + r_corner
y_max = H - d_inward - r_corner

len_top = x_max - x_min
len_corner = 0.5 * math.pi * r_corner
len_right = y_max - y_min
len_bottom = len_top
len_left = len_right
total_track = 2.0 * len_top + 2.0 * len_right + 4.0 * len_corner

def get_track_point_and_tangent(s):
    """Compute (x, y) and unit tangent (tx, ty) along the smooth rounded perimeter track."""
    s = s % total_track
    if s < len_top:
        return x_min + s, d_inward, 1.0, 0.0
    s -= len_top
    if s < len_corner:
        theta = (s / len_corner) * (0.5 * math.pi)
        return x_max + r_corner * math.sin(theta), y_min - r_corner * math.cos(theta), math.cos(theta), math.sin(theta)
    s -= len_corner
    if s < len_right:
        return W - d_inward, y_min + s, 0.0, 1.0
    s -= len_right
    if s < len_corner:
        theta = (s / len_corner) * (0.5 * math.pi)
        return x_max + r_corner * math.cos(theta), y_max + r_corner * math.sin(theta), -math.sin(theta), math.cos(theta)
    s -= len_corner
    if s < len_bottom:
        return x_max - s, H - d_inward, -1.0, 0.0
    s -= len_bottom
    if s < len_corner:
        theta = (s / len_corner) * (0.5 * math.pi)
        return x_min - r_corner * math.sin(theta), y_max + r_corner * math.sin(theta), -math.cos(theta), -math.sin(theta)
    s -= len_corner
    if s < len_left:
        return d_inward, y_max - s, 0.0, -1.0
    s -= len_left
    theta = (s / len_corner) * (0.5 * math.pi)
    return x_min - r_corner * math.cos(theta), y_min - r_corner * math.sin(theta), math.sin(theta), -math.cos(theta)

# Super-ellipse center mask
y_grid, x_grid = np.mgrid[0:H, 0:W].astype(np.float32)
cx, cy = W / 2.0, H / 2.0
u = np.abs(x_grid - cx) / cx
v = np.abs(y_grid - cy) / cy
p = 4.0
r_norm = (u**p + v**p)**(1.0 / p)
t_val = np.clip((r_norm - 0.62) / (0.92 - 0.62), 0.0, 1.0)
CENTER_MASK = t_val * t_val * (3.0 - 2.0 * t_val)

class PureCloud:
    def __init__(self, color_rgb, init_s, speed, sig_parallel=90.0, sig_perp=38.0, base_alpha=0.88, phase=0.0):
        self.color = np.array(color_rgb, dtype=np.float32)
        self.init_s = init_s
        self.speed = speed
        self.sig_parallel = sig_parallel
        self.sig_perp = sig_perp
        self.base_alpha = base_alpha
        self.phase = phase

def render_preview_frame(time_sec, state="listening", origin_x=None, origin_y=None, activation_progress=0.0):
    # 4 distinct clouds with coprimes speeds and wide spacing
    # Colors: Magenta, Cyan, Violet, Blue
    clouds = [
        PureCloud([255, 30, 160], init_s=80.0, speed=21.0, sig_parallel=95.0, sig_perp=38.0, base_alpha=0.88, phase=0.0),    # Magenta
        PureCloud([0, 235, 240], init_s=420.0, speed=16.0, sig_parallel=88.0, sig_perp=36.0, base_alpha=0.90, phase=1.7),     # Cyan
        PureCloud([150, 45, 255], init_s=720.0, speed=24.0, sig_parallel=92.0, sig_perp=40.0, base_alpha=0.86, phase=3.2),    # Violet
        PureCloud([40, 135, 255], init_s=980.0, speed=18.0, sig_parallel=86.0, sig_perp=35.0, base_alpha=0.84, phase=4.8),    # Blue
    ]

    # Global state settings
    if state == "activating":
        global_alpha = min(1.0, activation_progress * 1.5)
        speed_mult = 1.6
    elif state == "listening":
        global_alpha = 0.85
        speed_mult = 1.0
    elif state == "processing":
        global_alpha = 0.95
        speed_mult = 2.2
    elif state == "speaking":
        global_alpha = 0.88
        speed_mult = 1.2
    elif state == "deactivating":
        global_alpha = max(0.0, 1.0 - activation_progress)
        speed_mult = 0.4
    elif state == "error":
        global_alpha = 0.88
        speed_mult = 0.7
    else:
        global_alpha = 0.0
        speed_mult = 0.0

    acc_pre = np.zeros((H, W, 3), dtype=np.float32)
    acc_a = np.zeros((H, W), dtype=np.float32)

    for k, cl in enumerate(clouds):
        s_pos = (cl.init_s + cl.speed * speed_mult * time_sec + 22.0 * math.sin(time_sec * 0.5 + cl.phase)) % total_track
        x0, y0, tx, ty = get_track_point_and_tangent(s_pos)

        # Compute dynamic sig_x and sig_y based on track orientation
        sig_x = cl.sig_perp + (cl.sig_parallel - cl.sig_perp) * abs(tx)
        sig_y = cl.sig_perp + (cl.sig_parallel - cl.sig_perp) * abs(ty)

        # Pulse modulation per state
        if state == "listening":
            pulse = 0.65 + 0.35 * math.sin(time_sec * 1.8 + cl.phase)
        elif state == "processing":
            pulse = 0.70 + 0.30 * math.sin(time_sec * 12.0 + cl.phase * 3.0)
        elif state == "speaking":
            # Asynchronous speech cadence per cloud: different clouds pulse out of sync
            pulse = 0.45 + 0.40 * math.sin(time_sec * 7.5 + cl.phase) * math.cos(time_sec * 13.0 + 2.0 * cl.phase)
        elif state == "error":
            pulse = 0.70 + 0.30 * math.sin(time_sec * 2.8 + cl.phase)
        else:
            pulse = 0.8

        intensity = cl.base_alpha * pulse * global_alpha
        if intensity <= 0.01:
            continue

        d_sq = ((x_grid - x0)**2) / (2.0 * sig_x**2) + ((y_grid - y0)**2) / (2.0 * sig_y**2)
        g2d = np.exp(-d_sq) * intensity * CENTER_MASK

        # Color: in error state, shift palette to crimson, amber, coral
        if state == "error":
            err_pal = [
                [255, 45, 65],
                [255, 125, 35],
                [225, 35, 95],
                [255, 85, 45],
            ]
            col = np.array(err_pal[k % len(err_pal)], dtype=np.float32)
        else:
            col = cl.color

        acc_a = acc_a + g2d - (acc_a * g2d)
        for c in range(3):
            acc_pre[..., c] += g2d * col[c]

    # Activation bloom and wave
    if state == "activating" and origin_x is not None and origin_y is not None:
        ox = float(origin_x) * (float(W) / float(W_full))
        oy = float(origin_y) * (float(H) / float(H_full))
        p = activation_progress

        if p < 0.35:
            p_b = p / 0.35
            bloom_r = 14.0 + 20.0 * p_b
            d_sq = (x_grid - ox)**2 + (y_grid - oy)**2
            bloom = np.exp(-d_sq / (2.0 * bloom_r**2)) * min(1.0, p_b * 3.0)
            bloom_col = np.array([245, 80, 255], dtype=np.float32)
            acc_a = acc_a + bloom - (acc_a * bloom)
            for c in range(3):
                acc_pre[..., c] += bloom * bloom_col[c]

        elif p >= 0.20:
            p_w = (p - 0.20) / 0.70
            max_r = math.sqrt(W**2 + H**2) * 0.75
            wave_r = 18.0 + (max_r - 18.0) * p_w
            d = np.sqrt((x_grid - ox)**2 + (y_grid - oy)**2)
            sig_w = 26.0
            wave = np.exp(-((d - wave_r)**2) / (2.0 * sig_w**2)) * (1.0 - p_w**1.2) * 0.85
            wave_col = np.array([70, 215, 255], dtype=np.float32)
            acc_a = acc_a + wave - (acc_a * wave)
            for c in range(3):
                acc_pre[..., c] += wave * wave_col[c]

    buf = np.zeros((H, W, 4), dtype=np.uint8)
    np.clip(acc_pre, 0.0, 255.0, out=acc_pre)
    buf[..., 0] = acc_pre[..., 0].astype(np.uint8)  # R
    buf[..., 1] = acc_pre[..., 1].astype(np.uint8)  # G
    buf[..., 2] = acc_pre[..., 2].astype(np.uint8)  # B
    buf[..., 3] = (np.clip(acc_a, 0.0, 1.0) * 230.0).astype(np.uint8)  # A
    return buf

if __name__ == "__main__":
    os.makedirs("scratch/preview_pure", exist_ok=True)
    states = [
        ("listening_t1", 1.2, None, None, 0.0),
        ("listening_t2", 4.5, None, None, 0.0),
        ("processing", 2.2, None, None, 0.0),
        ("speaking", 2.8, None, None, 0.0),
        ("error", 3.2, None, None, 0.0),
        ("activating_bloom", 0.05, 1450, 780, 0.15),
        ("activating_wave", 0.18, 1450, 780, 0.45),
    ]
    for name, t, ox, oy, prog in states:
        buf = render_preview_frame(t, state=name.split("_")[0], origin_x=ox, origin_y=oy, activation_progress=prog)
        img = Image.fromarray(buf, mode="RGBA").resize((W_full, H_full), Image.Resampling.BILINEAR)
        bg = Image.new("RGBA", (W_full, H_full), (18, 22, 30, 255))
        composite = Image.alpha_composite(bg, img)
        composite.save(f"scratch/preview_pure/{name}.png")
        print(f"Saved scratch/preview_pure/{name}.png")
