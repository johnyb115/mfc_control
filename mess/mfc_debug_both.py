# ~/mfc_env/mfc_control/mfc_debug_both.py
import time, board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

i2c = busio.I2C(board.SCL, board.SDA)
dac = MCP4725(i2c, address=0x60)
ads = ADS1115(i2c); ads.gain = 2/3
a_flow = AnalogIn(ads, 0)   # A0  -> UFC pin 3 (flow monitor)
a_set  = AnalogIn(ads, 1)   # A1  -> UFC pin A (setpoint in)

def set_percent(p):
    p = max(0.0, min(100.0, float(p)))
    v = 5.0*p/100.0
    dac.normalized_value = v/5.0
    return v

def ave(ch, n=8, dt=0.01):
    s=0.0
    for _ in range(n):
        s += ch.voltage
        time.sleep(dt)
    return s/n

if __name__ == "__main__":
    for p in (0, 10, 20, 30, 40, 50):
        vset = set_percent(p)
        time.sleep(0.3)
        v_set_in = ave(a_set)
        v_flow   = ave(a_flow)
        print(f"SP={p:3.0f}%  DAC≈{vset:0.2f} V | pinA(meas)={v_set_in:0.3f} V | FLOW pin3={v_flow:0.3f} V")
        time.sleep(0.5)
