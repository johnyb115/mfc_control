let FS = 50.0; // default; server echoes real value in status

async function api(path, payload) {
  const r = await fetch(path, {
    method: payload ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: payload ? JSON.stringify(payload) : undefined
  });
  return await r.json();
}

async function poll() {
  try {
    const s = await api("/api/status");
    document.getElementById("pct").innerText = s.flow_percent.toFixed(1);
    document.getElementById("vm").innerText  = s.v_monitor.toFixed(3);
    document.getElementById("sccm").innerText= s.flow_sccm.toFixed(2);
    document.getElementById("fs").innerText  = s.fs_sccm.toFixed(3);
    document.getElementById("hw").innerText  = `DAC ${s.dac_addr} / ADC ${s.adc_addr}`;
    document.getElementById("bar").style.width = Math.max(0, Math.min(100, s.flow_percent)).toFixed(1) + "%";
    FS = s.fs_sccm;
    document.getElementById("fs_in").value = FS.toFixed(3);
  } catch (e) {
    console.log(e);
  }
}

async function setPercent() {
  const p = parseFloat(document.getElementById("sliderval").innerText);
  await api("/api/set_percent", { percent: p });
}

async function startToTarget() {
  const p = parseFloat(document.getElementById("sliderval").innerText);
  await api("/api/ramp", { p0: 0, p1: p, sec: 2 });
}

async function stopFlow() { await api("/api/stop", {}); }

async function setSccm() {
  const s = parseFloat(document.getElementById("sccm_in").value);
  if (isNaN(s) || s < 0) return;
  const p = Math.max(0, Math.min(100, (s/FS)*100));
  document.getElementById("slider").value = p;
  document.getElementById("sliderval").innerText = p.toFixed(1);
  await setPercent();
}

async function setFS() {
  const fs = parseFloat(document.getElementById("fs_in").value);
  if (!isNaN(fs) && fs > 0) {
    const r = await api("/api/set_fs", { fs_sccm: fs });
    FS = r.fs_sccm;
  }
}

async function runRamp() {
  const p0 = parseFloat(document.getElementById("r0").value);
  const p1 = parseFloat(document.getElementById("r1").value);
  const rt = parseFloat(document.getElementById("rt").value);
  if ([p0,p1,rt].some(v => isNaN(v))) return;
  await api("/api/ramp", { p0, p1, sec: rt });
}

// kick off polling
setInterval(poll, 1000/5);
poll();
