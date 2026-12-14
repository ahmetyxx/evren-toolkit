import time, sys
sys.path.insert(0, r"D:\EVREN-Toolkit")
import requests
from evren_toolkit.sources import _download_session, _session
url = "https://thumb.wikimedia.org/wikipedia/commons/thumb/7/75/Sarma.jpg/1280px-Sarma.jpg"
for label, sess in (("download_session", _download_session), ("api_session", _session)):
    s = sess()
    t0 = time.time()
    r = s.get(url, stream=True, timeout=(10, 30))
    first = None
    total = 0
    for ch in r.iter_content(262144):
        if first is None:
            first = time.time() - t0
        total += len(ch)
    print(label, "status", r.status_code, "bytes", total, "ttfb", round(first or -1, 2), "total_s", round(time.time() - t0, 2))
