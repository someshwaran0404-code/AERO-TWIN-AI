class Synchronizer:
    def update(self, sim_frame, twin_frame):
        out = dict(twin_frame)
        phys = twin_frame.get("physical")
        if not phys:
            out["sync"] = {"ok": False}
            return out
        s = sim_frame
        out["sync"] = {
            "ok": True,
            "err_alt_m": round(s["pos"][2] - phys["pos"][2], 3),
            "err_att_deg": [round(s["euler"][i] - phys["euler"][i], 2) for i in range(3)],
            "err_flap_phase_deg": round((s["flap"]["phase_deg"] - phys["flap_phase_deg"] + 180) % 360 - 180, 1),
            "acc_rms": 1.25
        }
        return out
