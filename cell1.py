# CELL 1: Colab GPU API + Tailscale (run on a T4 runtime)
import subprocess, secrets, time
from pathlib import Path
from google.colab import userdata

def sh(c): subprocess.run(c, shell=True, check=True)

sh("curl -fsSL https://tailscale.com/install.sh | sh")
sh("pip install -q fastapi uvicorn")
subprocess.Popen("tailscaled --tun=userspace-networking --state=/content/ts.state > /content/ts.log 2>&1",
                 shell=True, start_new_session=True)
time.sleep(5)
subprocess.run(["tailscale", "up", "--authkey=" + userdata.get("TAILSCALE_AUTH_KEY"),
                "--hostname=colab-ace"], check=True, timeout=120)

kf = Path("/content/gpu_api_key.txt")
if not kf.exists():
    kf.write_text(secrets.token_urlsafe(32))

Path("/content/api.py").write_text('''
import subprocess, secrets
from fastapi import FastAPI, Header, HTTPException
import torch, uvicorn
app = FastAPI()
KEY = open("/content/gpu_api_key.txt").read().strip()

def check(k):
    if not k or not secrets.compare_digest(k, KEY):
        raise HTTPException(401, "Invalid API key")

def out(r):
    return {"stdout": r.stdout[-50000:], "stderr": r.stderr[-50000:], "returncode": r.returncode}

@app.get("/health")
def health():
    ok = torch.cuda.is_available()
    return {"status": "ok", "cuda": ok, "gpu": torch.cuda.get_device_name(0) if ok else None}

@app.get("/gpu")
def gpu(x_api_key: str = Header(None)):
    check(x_api_key)
    return out(subprocess.run(["nvidia-smi"], capture_output=True, text=True))

@app.post("/run")
def run(req: dict, x_api_key: str = Header(None)):
    check(x_api_key)
    return out(subprocess.run(req["command"], shell=True, capture_output=True, text=True,
                              timeout=int(req.get("timeout", 300))))

uvicorn.run(app, host="127.0.0.1", port=8000)
''')
subprocess.Popen("python /content/api.py > /content/api.log 2>&1", shell=True, start_new_session=True)
time.sleep(10)
sh("tailscale serve --bg --tcp=8000 tcp://localhost:8000")
sh("curl -s http://localhost:8000/health")
print("\nGPU_API_KEY:", kf.read_text())
