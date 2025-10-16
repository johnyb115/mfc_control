import time, board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

# I²C bus
i2c = busio.I2C(board.SCL, board.SDA)

# DAC 0x60 (0–5 V out when powered at 5 V)
dac = MCP4725(i2c)

# ADC 0x48 (reads 0–5 V)
ads = ADS1115(i2c)
ads.gain = 2/3           # ±6.144 V full-scale
flow_in = AnalogIn(ads, 0)  # A0 input

def set_flow_percent(p):
    p = max(0.0, min(100.0, float(p)))
    v_set = 5.0 * p / 100.0
    dac.normalized_value = v_set / 5.0
    return v_set

def read_flow_percent(samples=5, delay=0.01):
    vals = []
    for _ in range(samples):
        vals.append(flow_in.voltage)
        time.sleep(delay)
    v = sum(vals)/len(vals)
    return 100.0 * (v / 5.0), v

if __name__ == "__main__":
    print("Step test 0→50→100→0 %FS")
    for p in (0, 10, 20, 30, 40, 50, 100, 0):
        vset = set_flow_percent(p)
        time.sleep(0.3)
        p_meas, v = read_flow_percent()
        print(f"SP={p:3.0f}% ({vset:0.2f} V)  MON≈{p_meas:5.1f}% ({v:0.3f} V)")
        time.sleep(0.5)
