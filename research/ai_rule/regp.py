import struct
def parse(d):
    out={}
    if len(d)<6 or struct.unpack_from('<I',d,0)[0]!=0x45AB3EFB: return out
    n=struct.unpack_from('<H',d,4)[0]
    for i in range(n):
        off=struct.unpack_from('<I',d,6+i*6+2)[0]
        kc,nl=struct.unpack_from('<HH',d,off)
        name=d[off+4:off+4+nl].decode('latin1')
        p=off+4+nl; keys={}
        for k in range(kc):
            q=off+struct.unpack_from('<I',d,p+k*6+2)[0]
            t=d[q]; kl=struct.unpack_from('<H',d,q+1)[0]
            kn=d[q+3:q+3+kl].decode('latin1'); q+=3+kl
            def one(t,q):
                if t==0: return struct.unpack_from('<i',d,q)[0],q+4
                if t==1: return struct.unpack_from('<f',d,q)[0],q+4
                if t==2:
                    l=struct.unpack_from('<H',d,q)[0]; return d[q+2:q+2+l].decode('latin1'),q+2+l
                return None,q
            if t&0x80:
                cnt=struct.unpack_from('<H',d,q)[0]; q+=2; arr=[]
                for j in range(cnt):
                    v,q=one(t&0x7f,q); arr.append(v)
                keys[kn]=arr
            else: keys[kn]=one(t,q)[0]
        out[name]=keys
    return out
