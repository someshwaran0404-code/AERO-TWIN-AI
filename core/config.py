from dataclasses import dataclass
@dataclass
class AircraftConfig:
    name: str = "AERO-BUTTERFLY DT"
    wingspan_m: float = 0.500
    wing_structure: str = "0.5 mm carbon-fibre rods"
    wing_membrane: str = "PET Mylar film"
    servo_model: str = "MG90S x2"
    mcu: str = "ESP32-C3"
    accelerometer: str = "ADXL345"
    battery_v_nominal: float = 3.7
    comm: str = "Wi-Fi / Bluetooth"
    mass_kg: float = 0.025
    wing_chord_m: float = 0.096
    body_length_m: float = 0.14
    body_diameter_m: float = 0.02
    cg_below_wing_m: float = 0.008
    inertia_ix: float = 2.5e-4
    inertia_iy: float = 1.8e-4
    inertia_iz: float = 4.0e-4
    flapping_hz_min: float = 2.0
    flapping_hz_max: float = 12.0
    flap_amp_deg: float = 50.0
    wing_incidence_deg: float = 6.0
    flap_dihedral_deg: float = 8.0
    wing_safe_min_deg: float = -55.0
    wing_safe_max_deg: float = 55.0
    servo_offset_deg: float = 15.0
    servo_travel_deg: float = 150.0
    battery_mah: float = 400.0
    battery_ri_ohm: float = 0.25
    g: float = 9.81
    def wing_area(self) -> float:
        return self.wingspan_m * self.wing_chord_m
    def weight_n(self) -> float:
        return self.mass_kg * self.g
    def wing_loading(self) -> float:
        return self.mass_kg * self.g / self.wing_area()
