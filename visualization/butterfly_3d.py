from core.config import AircraftConfig
WING_OUTLINE = [
    [0.015, 0.000], [0.060, 0.015], [0.090, 0.045], [0.100, 0.095],
    [0.085, 0.145], [0.055, 0.190], [0.010, 0.220], [-0.020, 0.235],
    [-0.045, 0.200], [-0.055, 0.130], [-0.060, 0.050], [-0.040, 0.010],
    [-0.020, 0.000]
]
VEINS = [
    [[0.015, 0.000], [0.090, 0.045]],
    [[0.015, 0.000], [0.100, 0.095]],
    [[0.005, 0.000], [0.055, 0.190]],
    [[-0.010, 0.000], [0.010, 0.220]]
]
def butterfly_payload(cfg):
    return {"wing": {"outline": WING_OUTLINE, "veins": VEINS, "rod_radius": 0.0012},
            "body": {"length": cfg.body_length_m, "diameter": cfg.body_diameter_m}}
