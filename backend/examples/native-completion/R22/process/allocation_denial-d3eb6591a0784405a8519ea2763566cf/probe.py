from pathlib import Path
a=[]
try:
 while len(a)<128:a.append(bytearray(1024*1024))
except MemoryError:Path('blocked.json').write_text(str(len(a)))
