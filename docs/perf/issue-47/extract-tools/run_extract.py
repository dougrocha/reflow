import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pypdfium2
from reflow.extract.parallel import extract_chunk
pdf = Path(sys.argv[2])
n = len(pypdfium2.PdfDocument(str(pdf)))
extract_chunk(pdf, 1, n)
