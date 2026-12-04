"""Compact, dependency-free result cards; no external image service."""
import struct
import zlib
from functools import lru_cache

FONT = {
    "G":("01110","10001","10000","10111","10001","10001","01110"),
    "R":("11110","10001","10001","11110","10100","10010","10001"),
    "E":("11111","10000","10000","11110","10000","10000","11111"),
    "N":("10001","11001","10101","10011","10001","10001","10001"),
    "D":("11110","10001","10001","10001","10001","10001","11110"),
    "S":("01111","10000","10000","01110","00001","00001","11110"),
    "I":("11111","00100","00100","00100","00100","00100","11111"),
    "M":("10001","11011","10101","10101","10001","10001","10001"),
    "U":("10001","10001","10001","10001","10001","10001","01110"),
    "L":("10000","10000","10000","10000","10000","10000","11111"),
    "A":("01110","10001","10001","11111","10001","10001","10001"),
    "O":("01110","10001","10001","10001","10001","10001","01110"),
}

@lru_cache(maxsize=2)
def result_card(status):
    if status not in ("GREEN","RED"):
        raise ValueError("Unknown card")
    w,h=640,144
    bg=(12,29,24) if status=="GREEN" else (35,18,24)
    fg=(77,242,151) if status=="GREEN" else (255,104,115)
    pixels=[bytearray(bytes(bg)*w) for _ in range(h)]
    def rect(x,y,ww,hh,color):
        for j in range(max(0,y),min(h,y+hh)):
            left,right=max(0,x),min(w,x+ww)
            if right>left:
                pixels[j][left*3:right*3]=bytes(color)*(right-left)
    def text(word,x,y,scale,color):
        for i,char in enumerate(word):
            for yy,line in enumerate(FONT[char]):
                for xx,bit in enumerate(line):
                    if bit=="1":
                        rect(x+i*6*scale+xx*scale,y+yy*scale,scale,scale,color)
    rect(0,0,8,h,fg)
    rect(8,0,w-8,2,fg)
    rect(8,h-2,w-8,2,fg)
    # Small status icon; lettering remains readable even without color.
    for y in range(22,122):
        for x in range(24,124):
            if (x-74)**2+(y-72)**2<=42**2:
                rect(x,y,1,1,fg)
    def stroke(x1,y1,x2,y2):
        for k in range(101):
            t=k/100
            rect(round(x1+(x2-x1)*t)-4,round(y1+(y2-y1)*t)-4,9,9,bg)
    if status=="GREEN":
        stroke(53,72,68,87)
        stroke(68,87,96,55)
    else:
        stroke(57,55,91,89)
        stroke(91,55,57,89)
    scale=11
    text(status,156,16,scale,fg)
    text("SIMULADO",158,108,3,(220,231,227))
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(b"\x00"+r for r in pixels),9))+chunk(b"IEND",b"")
