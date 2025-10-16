import time, board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

# ...
i2c = busio.I2C(board.SCL, board.SDA)
dac = MCP4725(i2c, address=0x60)   # <-- was defaulting to 0x62
ads = ADS1115(i2c)                 # ADS1115 is at 0x48 by default
# ...

ads.gain = 2/3           # ±6.144 V range, safe for 0–5 V
chan = AnalogIn(ads, 0)  # A0

print("Sweeping DAC 0→5 V and reading ADC…")
for v in [0, 1, 2, 3, 4, 5]:
    dac.normalized_value = v / 5.0     # set DAC output
    time.sleep(0.3)
    print(f"Set {v:.1f} V → ADC reads {chan.voltage:.3f} V")
