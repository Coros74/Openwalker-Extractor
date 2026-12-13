"""Original artificial PSG sequence and SDAT layout for integration tests."""
import struct
SEQ=1175
def align(b,n=4):
    return b+bytes(-len(b)%n)
def blk(tag,body):return tag+struct.pack("<I",8+len(body))+body

def synthetic_sdat(name=b"SEQ_GS_PHC",loop=True):
    # Source-independent original two-note PSG fixture; no commercial data.
    events=bytes([0x81,0,67,100,24,0x80,12,69,100,24,0x80,12])
    events+=bytes([0x94,2,0,0]) if loop else b"\xff"
    seqdata=blk(b"DATA",struct.pack("<I",28)+events)
    sseq=struct.pack("<4sHHIHH",b"SSEQ",0xfeff,0x100,16+len(seqdata),16,1)+seqdata
    bank=bytearray(74)
    struct.pack_into("<4sHHIHH",bank,0,b"SBNK",0xfeff,0x100,len(bank),16,1)
    struct.pack_into("<4sI",bank,16,b"DATA",len(bank)-16)
    struct.pack_into("<I",bank,0x38,1)
    struct.pack_into("<BHB",bank,0x3c,2,0x40,0)
    struct.pack_into("<HH6B",bank,0x40,3,0,60,127,100,127,100,64)
    # Eight offsets in the SYMB/INFO block headers.
    sym=bytearray(40)
    st=len(sym)
    sym.extend(struct.pack("<I",SEQ+1)+bytes((SEQ+1)*4))
    empty_sym=len(sym);sym.extend(bytes(4))
    nameoff=len(sym);sym.extend(name+b"\0")
    sym=bytearray(align(sym))
    struct.pack_into("<4sI8I",sym,0,b"SYMB",len(sym),st,*([empty_sym]*7))
    struct.pack_into("<I",sym,st+4+SEQ*4,nameoff)
    info=bytearray(40)
    it=len(info);info.extend(struct.pack("<I",SEQ+1)+bytes((SEQ+1)*4))
    ent=len(info);info.extend(struct.pack("<HHH4B",0,0,0,127,64,64,0))
    info=bytearray(align(info))
    bt=len(info);info.extend(struct.pack("<II",1,bt+8));info.extend(struct.pack("<6H",1,0,0xffff,0xffff,0xffff,0xffff))
    empty_info=len(info);info.extend(bytes(4))
    struct.pack_into("<4sI8I",info,0,b"INFO",len(info),it,empty_info,bt,*([empty_info]*5))
    struct.pack_into("<I",info,it+4+SEQ*4,ent)
    sympos=64;infopos=sympos+len(sym);fatpos=infopos+len(info);filepos=fatpos+44
    fileheader=12
    first=filepos+fileheader
    files=align(sseq)+bytes(bank)
    second=first+len(align(sseq))
    file=blk(b"FILE",struct.pack("<I",2)+files)
    fat=blk(b"FAT ",struct.pack("<I",2)+struct.pack("<4I",first,len(sseq),0,0)+struct.pack("<4I",second,len(bank),0,0))
    header=struct.pack("<4sHHIHH8I",b"SDAT",0xfeff,0x100,filepos+len(file),64,4,sympos,len(sym),infopos,len(info),fatpos,len(fat),filepos,len(file))
    return header+bytes(64-len(header))+sym+info+fat+file
