import sys,time
from pathlib import Path
from fea_backend.infrastructure.processes.windows import WindowsJob
from fea_backend.workers.monitor.process import child_environment
code="import subprocess,sys,time,os\nfrom pathlib import Path\np=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(60)'])\nPath('grandchild.pid').write_text(str(p.pid))\ntime.sleep(60)\n"
p=WindowsJob((sys.executable,'-I','-c',code),Path.cwd(),child_environment(Path.cwd(),1),128*1048576,30)
Path('child.pid').write_text(str(p.pid))
time.sleep(60)
