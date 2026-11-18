#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测文件行尾（一次性工具，用完即删）。"""
import pathlib
import sys

CR = b"\r"
LF = b"\n"
DCR = b"\r\r\n"
CRLF = b"\r\n"

for f in sys.argv[1:]:
    b = pathlib.Path(f).read_bytes()
    kind = "CRCRLF" if DCR in b else ("CRLF" if CRLF in b else "LF")
    print("%-58s %-7s cr=%d lf=%d" % (f, kind, b.count(CR), b.count(LF)))
