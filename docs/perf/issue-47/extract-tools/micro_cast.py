import timeit, ctypes, pypdfium2 as pdfium, pypdfium2.raw as c
doc = pdfium.PdfDocument("/home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71/samples/p17.pdf")
p = doc[20]; tp = p.get_textpage(); h = tp.raw
obj = c.FPDFText_GetTextObject(h, 5)
void_p, cast = ctypes.c_void_p, ctypes.cast
print(cast(obj, void_p).value, void_p.from_buffer(obj).value, ctypes.addressof(obj.contents))
n = 1000000
print("cast       ", timeit.timeit(lambda: cast(obj, void_p).value, number=n))
print("from_buffer", timeit.timeit(lambda: void_p.from_buffer(obj).value, number=n))
print("addressof  ", timeit.timeit(lambda: ctypes.addressof(obj.contents), number=n))
print("baseline lambda", timeit.timeit(lambda: None, number=n))
