import random, math
def environment_payload():
    rng = random.Random(42)
    trees = [{"x": round(math.cos(a)*r, 1), "y": round(math.sin(a)*r, 1), "s": round(rng.uniform(0.8, 1.4), 2)}
             for a, r in [(rng.uniform(0, 6.28), rng.uniform(15, 100)) for _ in range(50)]]
    return {"ground_r": 200.0, "trees": trees, "wind_particles": 200, "clouds": 8,
            "sky": "#a8cbf5", "fog": [40.0, 250.0]}
