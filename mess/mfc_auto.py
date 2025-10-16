# ~/mfc_env/mfc_control/mfc_auto.py
import time, board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

DAC_ADDRS = [0x60, 0x61, 0x62, 0x63]
ADC_ADDRS = [0x48, 0x49, 0x4A, 0x4B]
ADC_GAIN = 2/3
AVG_SAMPLES = 10
AVG_DELAY_S = 0.01
LOOPBACK_MIN_DELTA_V = 0.5   # if we don't see at least this between 0V and 5V, assume no loopback

def avg_read(ain, n=AVG_SAMPLES, d=AVG_DELAY_S):
    vals = []
    for _ in range(n):
        vals.append(ain.voltage)
        time.sleep(d)
    return sum(vals)/len(vals)

i2c = busio.I2C(board.SCL, board.SDA)

# Find DAC
dac = None; DAC_ADDR = None
for a in DAC_ADDRS:
    try:
        dac = MCP4725(i2c, address=a)
        dac.normalized_value = 0.0
        time.sleep(0.02)
        DAC_ADDR = a
        break
    except Exception:
        pass
if dac is None:
    raise RuntimeError("MCP4725 not found")

# Find ADC
ads = None; ADC_ADDR = None
for a in ADC_ADDRS:
    try:
        ads = ADS1115(i2c, address=a); ads.gain = ADC_GAIN
        ain = AnalogIn(ads, 0)  # A0
        _ = ain.voltage
        ADC_ADDR = a
        break
    except Exception:
        pass
if ads is None:
    raise RuntimeError("ADS1115 not found")

ain = AnalogIn(ads, 0)
print(f"Found DAC @ 0x{DAC_ADDR:02X}, ADC @ 0x{ADC_ADDR:02X}")

# Attempt loopback calibration; else fall back to identity mapping
def try_loopback_cal():
    dac.normalized_value = 0.0; time.sleep(0.2); v0 = avg_read(ain)
    dac.normalized_value = 1.0; time.sleep(0.2); v5 = avg_read(ain)
    dac.normalized_value = 0.0
    delta = v5 - v0
    print(f"Cal attempt: v0={v0:.4f} V, v5={v5:.4f} V, delta={delta:.4f} V")
    if abs(delta) >= LOOPBACK_MIN_DELTA_V:
        gain = (v5 - v0)/5.0
        offset = v0
        mode = "loopback"
    else:
        # No loopback detected; use identity 0..5V mapping for monitor
        gain = 1.0
        offset = 0.0
        mode = "identity"
    return mode, offset, gain

mode, offset, gain = try_loopback_cal()
print(f"Calibration mode: {mode}, gain={gain:.6f}, offset={offset:.6f}")

def set_percent(pct):
    pct = max(0.0, min(100.0, float(pct)))
    v_set = 5.0 * pct / 100.0
    dac.normalized_value = v_set / 5.0
    return v_set

def read_percent():
    v_meas = avg_read(ain)
    if mode == "loopback":
        v_set_est = (v_meas - offset)/max(gain, 1e-9)
        pct = 100.0 * (v_set_est/5.0)
    else:
        # Identity mapping for MFC monitor: 0..5V -> 0..100%
        pct = 100.0 * (v_meas/5.0)
    return max(0.0, min(100.0, pct)), v_meas

if __name__ == "__main__":
    print("Step test…")
    for p in (0, 10, 20, 30, 40, 50, 100, 0):
        vset = set_percent(p)
        time.sleep(0.3)
        pmon, vmon = read_percent()
        print(f"SP={p:3.0f}% ({vset:0.2f} V)  MON≈{pmon:5.1f}% ({vmon:0.3f} V)")
        time.sleep(0.4)
