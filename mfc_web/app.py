#!/usr/bin/env python3
import time, threading
from flask import Flask, jsonify, request, render_template

# ---- Hardware libs (already in your venv) ----
import board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

# ---- USER SETTINGS ----
FS_SCCM_DEFAULT = 50.0      # your MFC full-scale rating (sccm)
ADC_GAIN = 2/3              # ADS1115 gain so 0..5 V fits (±6.144 V)
UPDATE_HZ = 5.0             # background smoothing read rate
DAC_ADDRS = [0x60, 0x61, 0x62, 0x63]
ADC_ADDRS = [0x48, 0x49, 0x4A, 0x4B]
# -----------------------

def clamp(x, lo, hi):
    x = float(x)
    return lo if x < lo else (hi if x > hi else x)

class MFC:
    """MCP4725 (setpoint) + ADS1115 (flow monitor on A0). Identity map 0..5V -> 0..100%FS."""
    def __init__(self):
        self.i2c = busio.I2C(board.SCL, board.SDA)

        # DAC
        self.dac = None; self.dac_addr = None
        for a in DAC_ADDRS:
            try:
                d = MCP4725(self.i2c, address=a)
                d.normalized_value = 0.0
                self.dac = d; self.dac_addr = a; break
            except Exception:
                pass
        if self.dac is None: raise RuntimeError("MCP4725 DAC not found (0x60–0x63).")

        # ADC
        self.ads = None; self.adc_addr = None
        for a in ADC_ADDRS:
            try:
                ads = ADS1115(self.i2c, address=a)
                ads.gain = ADC_GAIN
                self.ads = ads; self.adc_addr = a; break
            except Exception:
                pass
        if self.ads is None: raise RuntimeError("ADS1115 ADC not found (0x48–0x4B).")

        self.ain_flow = AnalogIn(self.ads, 0)   # UFC pin 3 -> A0
        self._target_pct = 0.0
        self._flow_pct = 0.0
        self._vmon = 0.0
        self._fs_sccm = FS_SCCM_DEFAULT
        self._lock = threading.Lock()
        self._stop_flag = False

        self._write_percent(0.0)

    # conversions
    @staticmethod
    def pct_to_vset(pct): return 5.0 * clamp(pct, 0, 100) / 100.0
    @staticmethod
    def vmon_to_pct(v):   return clamp(100.0 * (v / 5.0), 0, 100)

    # outputs
    def _write_percent(self, pct):
        v = self.pct_to_vset(pct)
        self.dac.normalized_value = v / 5.0

    def set_percent(self, pct):
        with self._lock:
            self._target_pct = clamp(pct, 0, 100)
            self._write_percent(self._target_pct)
        return self._target_pct

    def stop(self): return self.set_percent(0.0)

    def set_fs(self, fs_sccm):
        with self._lock:
            self._fs_sccm = max(1e-6, float(fs_sccm))
        return self._fs_sccm

    def read_flow_once(self, samples=6, dt=0.01):
        s = 0.0
        for _ in range(samples):
            s += self.ain_flow.voltage
            time.sleep(dt)
        v = s / samples
        pct = self.vmon_to_pct(v)
        return pct, v

    def bg_poll_loop(self, hz=UPDATE_HZ):
        period = 1.0 / max(hz, 0.5)
        while not self._stop_flag:
            try:
                pct, v = self.read_flow_once()
                with self._lock:
                    self._flow_pct = pct
                    self._vmon = v
            except Exception:
                pass
            time.sleep(period)

    # exposed state
    def get_status(self):
        with self._lock:
            sccm = self._fs_sccm * self._flow_pct / 100.0
            return {
                "target_percent": self._target_pct,
                "flow_percent": self._flow_pct,
                "v_monitor": self._vmon,
                "fs_sccm": self._fs_sccm,
                "flow_sccm": sccm,
                "dac_addr": f"0x{self.dac_addr:02X}",
                "adc_addr": f"0x{self.adc_addr:02X}",
            }

# ---- Flask app ----
app = Flask(__name__, static_folder="static", template_folder="templates")
mfc = MFC()
threading.Thread(target=mfc.bg_poll_loop, daemon=True).start()

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/status")
def api_status():
    return jsonify(mfc.get_status())

@app.post("/api/set_percent")
def api_set_percent():
    pct = float(request.json.get("percent", 0))
    mfc.set_percent(pct)
    return jsonify({"ok": True})

@app.post("/api/stop")
def api_stop():
    mfc.stop()
    return jsonify({"ok": True})

@app.post("/api/set_fs")
def api_set_fs():
    fs = float(request.json.get("fs_sccm", FS_SCCM_DEFAULT))
    val = mfc.set_fs(fs)
    return jsonify({"ok": True, "fs_sccm": val})

@app.post("/api/ramp")
def api_ramp():
    p0  = clamp(float(request.json.get("p0", 0)), 0, 100)
    p1  = clamp(float(request.json.get("p1", 0)), 0, 100)
    sec = max(0.1, float(request.json.get("sec", 1.0)))

    def _ramp():
        steps = max(2, int(sec * 50))  # ~50 steps/sec
        dt = sec / (steps - 1)
        for i in range(steps):
            mfc.set_percent(p0 + (p1 - p0) * (i / (steps - 1)))
            time.sleep(dt)
    threading.Thread(target=_ramp, daemon=True).start()
    return jsonify({"ok": True})

if __name__ == "__main__":
    # listen on LAN
    app.run(host="0.0.0.0", port=5000, debug=False)
