#!/usr/bin/env python3
import threading, time, sys, math
import tkinter as tk
from tkinter import ttk, messagebox

# Hardware libs
import board, busio
from adafruit_mcp4725 import MCP4725
from adafruit_ads1x15.ads1115 import ADS1115
from adafruit_ads1x15.analog_in import AnalogIn

# ---------- USER SETTINGS ----------
FS_SCCM = 50.0          # your MFC full-scale (50 sccm N2)
ADC_GAIN = 2/3          # ADS1115 gain so 0..5 V is in range (±6.144V)
UPDATE_HZ = 5.0         # UI update rate
DAC_ADDRS = [0x60, 0x61, 0x62, 0x63]
ADC_ADDRS = [0x48, 0x49, 0x4A, 0x4B]
# ----------------------------------

def clamp(x, lo, hi): return min(max(float(x), lo), hi)

class MFC:
    """Minimal driver for MCP4725 (setpoint) + ADS1115 (flow monitor on A0)."""
    def __init__(self):
        self.i2c = busio.I2C(board.SCL, board.SDA)

        # Find DAC
        self.dac = None; self.dac_addr = None
        for a in DAC_ADDRS:
            try:
                d = MCP4725(self.i2c, address=a)
                d.normalized_value = 0.0
                self.dac = d; self.dac_addr = a; break
            except Exception:
                pass
        if self.dac is None:
            raise RuntimeError("MCP4725 DAC not found on 0x60–0x63")

        # Find ADC
        self.ads = None; self.adc_addr = None
        for a in ADC_ADDRS:
            try:
                ads = ADS1115(self.i2c, address=a)
                ads.gain = ADC_GAIN
                self.ads = ads; self.adc_addr = a; break
            except Exception:
                pass
        if self.ads is None:
            raise RuntimeError("ADS1115 ADC not found on 0x48–0x4B")

        # A0 is wired to UFC pin 3 (flow monitor 0..5V). Optional: wire A1 to pin A if you like.
        self.ain_flow = AnalogIn(self.ads, 0)

        # Start safe
        self.set_percent(0.0)

    # ---- Conversions ----
    @staticmethod
    def pct_to_vset(pct): return 5.0 * clamp(pct, 0, 100) / 100.0
    @staticmethod
    def vmon_to_pct(v):   return clamp(100.0 * (v / 5.0), 0, 100)  # identity 0..5V → 0..100%

    # ---- IO ----
    def set_percent(self, pct):
        v = self.pct_to_vset(pct)
        # MCP4725 expects 0..1 normalized
        self.dac.normalized_value = v / 5.0
        return v

    def stop(self): return self.set_percent(0.0)

    def read_flow(self, samples=6, dt=0.01):
        s = 0.0
        for _ in range(samples):
            s += self.ain_flow.voltage
            time.sleep(dt)
        v = s / samples
        pct = self.vmon_to_pct(v)
        return pct, v

class MFCApp:
    def __init__(self, root):
        self.root = root
        root.title("UFC-1660 Controller")
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Try to init hardware
        try:
            self.mfc = MFC()
        except Exception as e:
            messagebox.showerror("Hardware error", f"{e}\n\nCheck wiring & I²C.")
            sys.exit(1)

        self.running = True
        self.poll_thread = None
        self.ramp_thread = None
        self.target_pct = tk.DoubleVar(value=0.0)
        self.fs_sccm = tk.DoubleVar(value=FS_SCCM)

        # ---- UI ----
        frm = ttk.Frame(root, padding=10)
        frm.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        # Current readout
        self.lbl_pct   = ttk.Label(frm, text="Flow: --.- %FS", font=("Arial", 14, "bold"))
        self.lbl_v     = ttk.Label(frm, text="Monitor: -.--- V", font=("Arial", 11))
        self.lbl_sccm  = ttk.Label(frm, text="≈ --.- sccm", font=("Arial", 11))
        self.pb = ttk.Progressbar(frm, orient="horizontal", length=300, mode="determinate", maximum=100)

        self.lbl_pct.grid(row=0, column=0, columnspan=4, sticky="w")
        self.lbl_v.grid(row=1, column=0, columnspan=4, sticky="w")
        self.lbl_sccm.grid(row=2, column=0, columnspan=4, sticky="w")
        self.pb.grid(row=3, column=0, columnspan=4, pady=(4,10), sticky="we")

        # Target controls
        ttk.Label(frm, text="Target (%FS):").grid(row=4, column=0, sticky="e")
        self.scale = ttk.Scale(frm, from_=0, to=100, variable=self.target_pct, orient="horizontal", length=260)
        self.scale.grid(row=4, column=1, columnspan=2, sticky="we", padx=4)

        ttk.Button(frm, text="Set", command=self.cmd_set).grid(row=4, column=3, sticky="we")

        ttk.Label(frm, text="Full-scale (sccm):").grid(row=5, column=0, sticky="e")
        self.entry_fs = ttk.Entry(frm, width=8, textvariable=self.fs_sccm)
        self.entry_fs.grid(row=5, column=1, sticky="w")
        ttk.Button(frm, text="Start 0→Target", command=self.cmd_start).grid(row=5, column=2, sticky="we")
        ttk.Button(frm, text="Stop (0%)", command=self.cmd_stop).grid(row=5, column=3, sticky="we")

        # SCCM quick set
        ttk.Label(frm, text="Set by sccm:").grid(row=6, column=0, sticky="e")
        self.entry_sccm = ttk.Entry(frm, width=8)
        self.entry_sccm.grid(row=6, column=1, sticky="w")
        ttk.Button(frm, text="Set sccm", command=self.cmd_set_sccm).grid(row=6, column=2, sticky="we")

        # Ramp controls
        ttk.Label(frm, text="Ramp from %:").grid(row=7, column=0, sticky="e")
        self.entry_r0 = ttk.Entry(frm, width=6); self.entry_r0.insert(0, "0")
        self.entry_r0.grid(row=7, column=1, sticky="w")

        ttk.Label(frm, text="to %:").grid(row=7, column=2, sticky="e")
        self.entry_r1 = ttk.Entry(frm, width=6); self.entry_r1.insert(0, "50")
        self.entry_r1.grid(row=7, column=3, sticky="w")

        ttk.Label(frm, text="over s:").grid(row=8, column=0, sticky="e")
        self.entry_rt = ttk.Entry(frm, width=6); self.entry_rt.insert(0, "5")
        self.entry_rt.grid(row=8, column=1, sticky="w")
        ttk.Button(frm, text="Run Ramp", command=self.cmd_ramp).grid(row=8, column=2, columnspan=2, sticky="we")

        # Status line
        self.status = ttk.Label(frm, text=f"DAC 0x{self.mfc.dac_addr:02X} | ADC 0x{self.mfc.adc_addr:02X}", foreground="#666")
        self.status.grid(row=9, column=0, columnspan=4, sticky="w", pady=(8,0))

        # Start background polling
        self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.poll_thread.start()

    # ---- Commands ----
    def cmd_set(self):
        p = clamp(self.target_pct.get(), 0, 100)
        self.mfc.set_percent(p)

    def cmd_start(self):
        # Safe: start from 0 then step to target
        tgt = clamp(self.target_pct.get(), 0, 100)
        self.mfc.set_percent(0.0)
        self._do_ramp_async(0.0, tgt, seconds=2.0)

    def cmd_stop(self):
        self.mfc.stop()

    def cmd_set_sccm(self):
        try:
            sccm = float(self.entry_sccm.get())
            fs   = max(1e-6, float(self.fs_sccm.get()))
            pct  = 100.0 * sccm / fs
            pct  = clamp(pct, 0, 100)
            self.target_pct.set(pct)
            self.mfc.set_percent(pct)
        except ValueError:
            messagebox.showerror("Input error", "Enter a number for sccm.")

    def cmd_ramp(self):
        try:
            p0  = float(self.entry_r0.get())
            p1  = float(self.entry_r1.get())
            sec = float(self.entry_rt.get())
        except ValueError:
            messagebox.showerror("Input error", "Ramp values must be numbers.")
            return
        self._do_ramp_async(p0, p1, sec)

    # ---- Helpers ----
    def _do_ramp_async(self, p0, p1, seconds, steps=60):
        if self.ramp_thread and self.ramp_thread.is_alive():
            messagebox.showwarning("Busy", "Ramp already running.")
            return
        p0 = clamp(p0, 0, 100); p1 = clamp(p1, 0, 100)
        seconds = max(0.1, float(seconds))
        steps = max(2, int(steps))
        def _ramp():
            dt = seconds / (steps - 1)
            for i in range(steps):
                if not self.running: break
                p = p0 + (p1 - p0) * (i / (steps - 1))
                self.mfc.set_percent(p)
                time.sleep(dt)
        self.ramp_thread = threading.Thread(target=_ramp, daemon=True)
        self.ramp_thread.start()

    def _poll_loop(self):
        period = 1.0 / max(UPDATE_HZ, 0.5)
        while self.running:
            try:
                pct, v = self.mfc.read_flow()
            except Exception as e:
                pct, v = float('nan'), float('nan')
                self.status.config(text=f"I/O error: {e}")
            # update UI safely in main thread
            self.root.after(0, self._update_ui, pct, v)
            time.sleep(period)

    def _update_ui(self, pct, v):
        if math.isnan(pct):
            self.lbl_pct.config(text="Flow: --- %FS")
            self.lbl_v.config(text="Monitor: --- V")
            self.lbl_sccm.config(text="≈ --- sccm")
            self.pb['value'] = 0
            return
        fs = max(1e-6, self.fs_sccm.get())
        sccm = fs * pct / 100.0
        self.lbl_pct.config(text=f"Flow: {pct:5.1f} %FS")
        self.lbl_v.config(text=f"Monitor: {v:0.3f} V")
        self.lbl_sccm.config(text=f"≈ {sccm:0.2f} sccm  (FS={fs:g} sccm)")
        self.pb['value'] = pct

    def on_close(self):
        self.running = False
        try:
            self.mfc.stop()
        except Exception:
            pass
        self.root.after(200, self.root.destroy)

if __name__ == "__main__":
    root = tk.Tk()
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    app = MFCApp(root)
    root.mainloop()
