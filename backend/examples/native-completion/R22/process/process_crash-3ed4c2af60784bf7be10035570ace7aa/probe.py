import subprocess,sys,time,os
from pathlib import Path
p=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(60)'])
Path('grandchild.pid').write_text(str(p.pid))
os._exit(37)
