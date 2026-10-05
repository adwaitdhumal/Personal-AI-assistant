"""Test radiant, additive, organic Siri-style ambient light fields with smooth super-ellipse falloff."""
import os
import math
import numpy as np
from PIL import Image

W, H = 1536, 864

class LightFieldEmitter:
    def __init__(self, color_rgb, speed, perim_pos, sigma_along=420.0, sigma_inward=200.0, max_alpha=0.98, phase=0.0):
        self.color = np.array(color_rgb, dtype=np.float32)  # [R, G, B]
        self.speed = speed
        self.perim_pos = perim_pos
        self.sigma_along = sigma_along
        self.sigma_inward = sigma_inward
        self.max_alpha = max_alpha
        self.phase = phase

def get_emitter_coords(s, w, h):
    """Convert perimeter coordinate s to (x, y) slightly outside screen edges for ultra-soft entry."""
    p = 2.0 * (w + h)
    s = s % p
    if s < w:
        return float(s), -20.0, 'top'
    s -= w
    if s < h:
        return float(w + 20.0), float(s), 'right'
    s -= h
    if s < w:
        return float(w - s), float(h + 20.0), 'bottom'
    s -= h
    return -20.0, float(h - s), 'left'

# Pre-compute static smooth super-ellipse mask
_cy, _cx = H / 2.0, W / 2.0
_y, _x = np.mgrid[0:H, 0:W].astype(np.float32)
_u = np.abs(_x - _cx) / _cx
_v = np.abs(_y - _cy) / _cy
_p = 4.0
_r_norm = (_u**_p + _v**_p)**(1.0 / _p)
# smoothstep from 0.65 to 0.95
_t = np.clip((_r_norm - 0.65) / (0.95 - 0.65), 0.0, 1.0)
SMOOTH_PERIMETER_MASK = _t * _t * (3.0 - 2.0 * _t)

def render_organic_frame(time_sec, state="listening", origin_x=None, origin_y=None, activation_progress=0.0):
    buf = np.zeros((H, W, 4), dtype=np.uint8)

    # 5 rich, radiant, high-luminance Siri emitters
    # Deep Neon Violet (#8A2BE2), Radiant Magenta (#FF0099), Glowing Cyan (#00F0FF),
    # Electric Azure (#1E88E5), Warm Sunset Peach (#FF4081)
    emitters = [
        LightFieldEmitter([170, 45, 255], speed=90.0, perim_pos=300.0, sigma_along=460.0, sigma_inward=210.0, max_alpha=0.98, phase=0.0),
        LightFieldEmitter([255, 15, 170], speed=120.0, perim_pos=1500.0, sigma_along=420.0, sigma_inward=200.0, max_alpha=0.96, phase=1.7),
        LightFieldEmitter([0, 245, 255], speed=80.0, perim_pos=2700.0, sigma_along=480.0, sigma_inward=220.0, max_alpha=0.95, phase=3.1),
        LightFieldEmitter([35, 145, 255], speed=105.0, perim_pos=3800.0, sigma_along=440.0, sigma_inward=210.0, max_alpha=0.96, phase=4.6),
        LightFieldEmitter([255, 75, 140], speed=70.0, perim_pos=4600.0, sigma_along=400.0, sigma_inward=190.0, max_alpha=0.92, phase=5.8),
    ]

    p_total = 2.0 * (W + H)

    if state == "activating":
        global_alpha = min(1.0, activation_progress * 1.5)
        speed_mult = 1.6
    elif state == "listening":
        global_alpha = 0.92
        speed_mult = 1.0
    elif state == "processing":
        global_alpha = 0.98
        speed_mult = 2.4
    elif state == "speaking":
        cadence = 0.70 + 0.30 * (0.6 * math.sin(time_sec * 8.0) + 0.4 * math.sin(time_sec * 13.0))
        global_alpha = 0.90 * cadence
        speed_mult = 1.3
    elif state == "deactivating":
        global_alpha = max(0.0, 1.0 - activation_progress)
        speed_mult = 0.4
    else:
        global_alpha = 0.0
        speed_mult = 0.0

    acc_pre_rgb = np.zeros((H, W, 3), dtype=np.float32)
    acc_alpha = np.zeros((H, W), dtype=np.float32)

    for em in emitters:
        pos = (em.perim_pos + em.speed * speed_mult * time_sec + 80.0 * math.sin(time_sec * 0.7 + em.phase)) % p_total
        ex, ey, edge = get_emitter_coords(pos, W, H)

        pulse = 0.75 + 0.25 * math.sin(time_sec * 2.2 + em.phase)
        if state == "processing":
            pulse *= (0.85 + 0.15 * math.sin(time_sec * 15.0 + em.phase * 4.0))
        intensity = em.max_alpha * pulse * global_alpha

        if intensity <= 0.01:
            continue

        if edge in ('top', 'bottom'):
            sig_x = em.sigma_along
            sig_y = em.sigma_inward * (0.9 + 0.2 * math.sin(time_sec * 1.5 + em.phase))
        else:
            sig_x = em.sigma_inward * (0.9 + 0.2 * math.sin(time_sec * 1.5 + em.phase))
            sig_y = em.sigma_along

        x_min = max(0, int(ex - 2.8 * sig_x))
        x_max = min(W, int(ex + 2.8 * sig_x))
        y_min = max(0, int(ey - 2.8 * sig_y))
        y_max = min(H, int(ey + 2.8 * sig_y))

        if x_max <= x_min or y_max <= y_min:
            continue

        xs = np.arange(x_min, x_max, dtype=np.float32)
        ys = np.arange(y_min, y_max, dtype=np.float32)[:, None]

        gx = np.exp(-((xs - ex)**2) / (2.0 * sig_x**2))[None, :]
        gy = np.exp(-((ys - ey)**2) / (2.0 * sig_y**2))
        field_a = (gy * gx) * intensity

        # Multiply by super-ellipse smooth perimeter mask in subgrid
        field_a *= SMOOTH_PERIMETER_MASK[y_min:y_max, x_min:x_max]

        # Optical screen blend for alpha
        sub_a = acc_alpha[y_min:y_max, x_min:x_max]
        acc_alpha[y_min:y_max, x_min:x_max] = sub_a + field_a - (sub_a * field_a)

        # Additive pre-multiplied RGB
        for c in range(3):
            acc_pre_rgb[y_min:y_max, x_min:x_max, c] += field_a * em.color[c]

    # Pre-multiplied BGRA clamping
    acc_alpha_clamped = np.clip(acc_alpha, 0.0, 1.0)
    for c in range(3):
        acc_pre_rgb[..., c] = np.clip(acc_pre_rgb[..., c], 0.0, 255.0)

    buf[..., :3] = acc_pre_rgb.astype(np.uint8)
    buf[..., 3] = (acc_alpha_clamped * 245.0).astype(np.uint8)

    # -------------------------------------------------------------------------
    # Activation Phase: Bloom & Expanding Traveling Wavefront
    # -------------------------------------------------------------------------
    if state == "activating" and origin_x is not None and origin_y is not None:
        p = activation_progress
        ox, oy = float(origin_x), float(origin_y)

        # Phase A: Origin Bloom (p: 0.0 -> 0.35)
        if p < 0.40:
            bloom_p = p / 0.40
            bloom_r = 35.0 + 60.0 * bloom_p
            bloom_alpha = min(1.0, bloom_p * 2.8) * (1.0 - bloom_p * 0.3)
            
            x_min = max(0, int(ox - bloom_r * 3.0))
            x_max = min(W, int(ox + bloom_r * 3.0))
            y_min = max(0, int(oy - bloom_r * 3.0))
            y_max = min(H, int(oy + bloom_r * 3.0))

            if x_max > x_min and y_max > y_min:
                yg, xg = np.mgrid[y_min:y_max, x_min:x_max]
                dist_sq = (xg - ox)**2 + (yg - oy)**2
                bloom = np.exp(-dist_sq / (2.0 * bloom_r**2)) * bloom_alpha
                bloom_rgb = np.array([245, 90, 255], dtype=np.float32)
                
                sub_a = buf[y_min:y_max, x_min:x_max, 3].astype(np.float32) / 255.0
                new_a = sub_a + bloom - (sub_a * bloom)
                buf[y_min:y_max, x_min:x_max, 3] = (np.clip(new_a, 0.0, 1.0) * 255.0).astype(np.uint8)
                for c in range(3):
                    cur_c = buf[y_min:y_max, x_min:x_max, c].astype(np.float32)
                    buf[y_min:y_max, x_min:x_max, c] = np.clip(cur_c + bloom * bloom_rgb[c], 0.0, 255.0).astype(np.uint8)

        # Phase B & C: Traveling Wavefront (p: 0.15 -> 0.85)
        if p >= 0.15:
            wave_p = (p - 0.15) / 0.70
            max_r = math.sqrt(W**2 + H**2) * 0.75
            wave_r = 60.0 + (max_r - 60.0) * wave_p
            wave_sigma = 90.0
            wave_intensity = (1.0 - wave_p**1.3) * 0.90

            if wave_intensity > 0.05:
                x_min = max(0, int(ox - wave_r - wave_sigma * 2.5))
                x_max = min(W, int(ox + wave_r + wave_sigma * 2.5))
                y_min = max(0, int(oy - wave_r - wave_sigma * 2.5))
                y_max = min(H, int(oy + wave_r + wave_sigma * 2.5))

                if x_max > x_min and y_max > y_min:
                    yg, xg = np.mgrid[y_min:y_max, x_min:x_max]
                    d = np.sqrt((xg - ox)**2 + (yg - oy)**2)
                    wave = np.exp(-((d - wave_r)**2) / (2.0 * wave_sigma**2)) * wave_intensity
                    wave_rgb = np.array([90, 210, 255], dtype=np.float32)
                    
                    sub_a = buf[y_min:y_max, x_min:x_max, 3].astype(np.float32) / 255.0
                    new_a = sub_a + wave - (sub_a * wave)
                    buf[y_min:y_max, x_min:x_max, 3] = (np.clip(new_a, 0.0, 1.0) * 255.0).astype(np.uint8)
                    for c in range(3):
                        cur_c = buf[y_min:y_max, x_min:x_max, c].astype(np.float32)
                        buf[y_min:y_max, x_min:x_max, c] = np.clip(cur_c + wave * wave_rgb[c], 0.0, 255.0).astype(np.uint8)

    return buf

if __name__ == "__main__":
    os.makedirs("scratch/preview", exist_ok=True)
    states = [
        ("listening", 1.8, None, None, 0.0),
        ("processing", 2.2, None, None, 0.0),
        ("speaking", 2.8, None, None, 0.0),
        ("activating_origin", 0.05, 1400, 750, 0.1),
        ("activating_expand", 0.15, 1400, 750, 0.35),
        ("activating_propagate", 0.25, 1400, 750, 0.65),
    ]
    for name, t, ox, oy, prog in states:
        buf = render_organic_frame(t, state=name.split("_")[0], origin_x=ox, origin_y=oy, activation_progress=prog)
        img = Image.fromarray(buf, mode="RGBA")
        bg = Image.new("RGBA", (W, H), (20, 24, 33, 255))
        composite = Image.alpha_composite(bg, img)
        composite.save(f"scratch/preview/{name}.png")
        print(f"Saved scratch/preview/{name}.png")
