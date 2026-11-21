import os,json
from pathlib import Path
Path('env.json').write_text(json.dumps(dict(os.environ)))
