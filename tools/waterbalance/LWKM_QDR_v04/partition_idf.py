"""Read stream IDFs with the optional iMODFLOW comment block. Original prior reader unchanged."""
from pathlib import Path
import struct
import numpy as np
from previous import require

class PartitionRaster:
    def __init__(self,path):
        self.path=Path(path)
        with self.path.open('rb') as f:
            raw=f.read(4);require(len(raw)==4,'Short IDF '+str(path));magic=struct.unpack('<i',raw)[0]
            require(magic in (1271,2295,2296),'Unrecognized IDF '+str(path));double=magic!=1271
            if double: f.read(4)
            self.nx,self.ny=struct.unpack('<2q' if double else '<2i',f.read(16 if double else 8))
            self.x0,self.x1,self.y0,self.y1,_,_,self.nodata=struct.unpack('<7d' if double else '<7f',f.read(56 if double else 28))
            neq,tb=f.read(2);f.read(6 if double else 2)
            require(neq==0,'Non-equidistant IDF '+str(path));self.dx,self.dy=struct.unpack('<2d' if double else '<2f',f.read(16 if double else 8))
            if tb:f.read(16 if double else 8)
            off=f.tell()
            require(0<self.nx<=10000 and 0<self.ny<=10000 and abs(self.dx-250)<1e-6 and abs(self.dy-250)<1e-6 and abs(self.x1-self.x0-self.nx*self.dx)<.01 and abs(self.y1-self.y0-self.ny*self.dy)<.01,'Unexpected geometry '+str(path))
            count=self.nx*self.ny;typ='<f8' if double else '<f4'
            end=off+count*np.dtype(typ).itemsize; size=self.path.stat().st_size
            require(size>=end, f'Truncated IDF payload {path}: bytes={size}, expected_at_least={end}, nx={self.nx}, ny={self.ny}, header={off}')
            self.data=np.fromfile(f,dtype=typ,count=count).reshape((self.ny,self.nx))
            self.footer_bytes=size-end
            self.comment_words=0
            if self.footer_bytes:
                # IDFWRITE -> IDFWRITECOMMENT (IDATA=1), imod_idf_lib.f90.
                # IADIT=1, N four-character words; double format has two 32-bit zero pads.
                hsize=16 if double else 8
                head=f.read(hsize)
                require(len(head)==hsize, f'Short IDF comment header {path}: extra={self.footer_bytes}')
                words=struct.unpack('<4i' if double else '<2i',head)
                flag,n=(words[0],words[2]) if double else words
                pads_ok=not double or (words[1]==0 and words[3]==0)
                require(flag==1 and pads_ok and n>=0 and self.footer_bytes==hsize+4*n,
                        f'Unknown IDF trailer {path}: bytes={size}, raster_end={end}, extra={self.footer_bytes}, header_hex={head.hex()}, declared_words={n}')
                self.comment_words=n
                # The footer is metadata only; raster values are unchanged.

        missing=(self.data==self.nodata)|(np.isnan(self.data)&np.isnan(self.nodata))
        require(not np.any((~missing)&((~np.isfinite(self.data))|(np.abs(self.data)>=1e35))),'Invalid non-NoData values '+str(path))
        self.geo=(self.nx,self.ny,self.x0,self.y1,self.dx,self.dy)
    def valid(self):return np.isfinite(self.data)&(self.data!=self.nodata)&(np.abs(self.data)<1e35)
