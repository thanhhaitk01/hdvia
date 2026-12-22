"""QA only: create a private SQLite vector pack from the verified z10 archive."""
from pathlib import Path
import struct, gzip, hashlib, sqlite3, json, sys
from urllib.parse import quote
from basemap_private_bundle import MAX_PACK, MAX_RESOURCE, FORMAT

def varints(buf):
    acc=shift=0
    for x in buf:
        acc|=(x&127)<<shift
        if x<128:
            yield acc
            acc=shift=0
        else:shift+=7
    assert shift==0

def build(archive, pack, assets=None):
    raw=Path(archive).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=="2096f47ec3abe1d17e749e9fbc53b4462e740f85de0bc97b5a9f6fd45ae59635"
    assert raw[:8]==b"PMTiles\x03" and raw[97]==2 and raw[98]==2
    ro,rl,mo,ml,lo,ll,to,tl=struct.unpack_from("<8Q",raw,8)
    def directory(start,length):
        v=iter(varints(gzip.decompress(raw[start:start+length])));n=next(v)
        ids=[];last=0
        for _ in range(n):last+=next(v);ids.append(last)
        runs=[next(v) for _ in range(n)];sizes=[next(v) for _ in range(n)];offsets=[]
        for j in range(n):
            x=next(v);offsets.append(x-1 if x else offsets[-1]+sizes[j-1])
        assert next(v,None) is None
        for tid,run,size,offset in zip(ids,runs,sizes,offsets):
            if run:yield tid,run,to+offset,size
            else:yield from directory(lo+offset,size)
    def zxy(tid):
        z=0
        while tid >= ((1<<(2*z))-1)//3 + (1<<(2*z)):z+=1
        d=tid-((1<<(2*z))-1)//3;x=y=0;s=1
        while s<(1<<z):
            rx=1&(d//2);ry=1&(d^rx)
            if ry==0:
                if rx==1:x=s-1-x;y=s-1-y
                x,y=y,x
            x+=s*rx;y+=s*ry;d//=4;s*=2
        return z,x,y
    rows=sorted(directory(ro,rl))
    assert len(rows)==2456 and sum(r[1] for r in rows)==3249
    pack=Path(pack)
    pack.parent.mkdir(parents=True,exist_ok=True)
    assert not pack.exists()
    with sqlite3.connect(pack) as db:
        db.executescript("""
        CREATE TABLE metadata(format TEXT NOT NULL);
        CREATE TABLE blobs(id INTEGER PRIMARY KEY, encoding TEXT NOT NULL,raw_size INTEGER NOT NULL,raw_sha TEXT NOT NULL,payload BLOB NOT NULL);
        CREATE TABLE resources(path TEXT PRIMARY KEY,content_type TEXT NOT NULL,blob_id INTEGER NOT NULL REFERENCES blobs(id));
        """)
        db.execute("INSERT INTO metadata VALUES (?)",(FORMAT,))
        seen={}
        for tid,run,offset,size in rows:
            key=(offset,size)
            if key not in seen:
                encoded=raw[offset:offset+size];body=gzip.decompress(encoded)
                assert 0<len(encoded)<=MAX_RESOURCE and 0<len(body)<=MAX_RESOURCE
                seen[key]=db.execute("INSERT INTO blobs(encoding,raw_size,raw_sha,payload) VALUES ('gzip',?,?,?)",(len(body),hashlib.sha256(body).hexdigest(),encoded)).lastrowid
            for delta in range(run):
                z,x,y=zxy(tid+delta)
                assert 0<=z<=10
                db.execute("INSERT INTO resources VALUES (?,?,?)",(f"/basemap/tiles/{z}/{x}/{y}.pbf","application/vnd.mapbox-vector-tile",seen[key]))
        assert len(seen)==1922
        assert db.execute("SELECT count(*) FROM resources").fetchone()[0]==3249
        if assets:
            folder=Path(assets)
            index=json.loads((folder/"asset-checksums.json").read_text())
            assert index["commit"]=="028c18f713baecad011301ff7a69acc39bcc2ae7"
            for entry in index["assets"]:
                name=entry["path"]
                if name.startswith("fonts/") and name.endswith(".pbf"):
                    font,range_name=name.split("/")[1:]
                    path=f"/basemap/glyphs/{quote(font,safe=',')}/{range_name}"
                    ct="application/x-protobuf"
                elif name.startswith("sprites/v4/"):
                    filename=name.rsplit("/",1)[1]
                    path="/basemap/sprite/"+filename
                    ct="image/png" if filename.endswith(".png") else "application/json"
                else:continue
                data=(folder/name).read_bytes()
                assert 0<len(data)<=MAX_RESOURCE and hashlib.sha256(data).hexdigest()==entry["sha256"]
                bid=db.execute("INSERT INTO blobs(encoding,raw_size,raw_sha,payload) VALUES ('identity',?,?,?)",(len(data),entry["sha256"],data)).lastrowid
                db.execute("INSERT INTO resources VALUES (?,?,?)",(path,ct,bid))
            assert db.execute("SELECT count(*) FROM resources").fetchone()[0]==3249+76
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
    assert 0<pack.stat().st_size<=MAX_PACK
    return hashlib.sha256(pack.read_bytes()).hexdigest()

if __name__=="__main__":print("PACK_SHA",build(sys.argv[1],sys.argv[2],sys.argv[3] if len(sys.argv)>3 else None))
