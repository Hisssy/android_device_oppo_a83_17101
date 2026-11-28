from collections import deque
from hashlib import sha256
from pathlib import Path
from subprocess import run
from sys import executable
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import os, re, tarfile

root=Path(__file__).resolve().parent
repo=Path.cwd()
archive=Path(Path("fl").read_text().strip()).expanduser().resolve()
decoder=(repo/"out/a83/runs/2026-11-20-25-stock-ota/ozip-tool/ozipdecrypt.py").resolve()
source=Path("out/a83/runs/2026-11-23-239-a40-vendor/extracted/vendor/lib64").resolve()
pie=Path("out/los16/out/target/product/a83_17101/system/lib64").resolve()
last=Path("../a83-device-backup/2026-11-25-267-los16-camera-stock/a40-camera-system.tar.gz").resolve()
keep_pie={"libc.so","libm.so","libdl.so","liblog.so","ld-android.so"}

with archive.open("rb") as file:
    digest=sha256()
    while block:=file.read(4*1024*1024):
        digest.update(block)
assert digest.hexdigest()=="443b37a04963c2b68ed7d07c27ef4b87bfda3893cbe08c8af67306821a850df8"
assert run(["git","-C",decoder.parent,"rev-parse","HEAD"],capture_output=True,text=True,check=True).stdout.strip()=="eb93b3f3fb7be3564cc546c88699ab4062a04928"

def elf(path, *args):
    return run(["readelf",*args,path],capture_output=True,text=True,check=True).stdout

with TemporaryDirectory(dir=root) as tmp, ZipFile(archive) as ota:
    temp=Path(tmp)
    recovered=temp/"recovered"
    recovered.mkdir()
    with tarfile.open(last,"r:gz") as packed:
        packed.extractall(recovered,filter="data")
    shim=temp/"Crypto"
    shim.mkdir()
    (shim/"__init__.py").write_text("")
    (shim/"Cipher.py").write_text("""
from subprocess import run
class ECB:
    def __init__(self,key): self.key=key
    def decrypt(self,data):
        return run(["openssl","enc","-d","-aes-128-ecb","-nopad","-nosalt","-K",self.key.hex()],
                   input=data,capture_output=True,check=True).stdout
class AES:
    MODE_ECB=1
    @staticmethod
    def new(key,mode):
        if mode!=1 or len(key)!=16: raise ValueError("expected AES-128 ECB")
        return ECB(key)
""")
    ota_names=set(ota.namelist())
    selected, deps, missing={}, {}, set()
    seen=set()
    queue=deque(["hw/camera.mt6763.so"])
    batch=0
    while queue:
        fetch={}
        while queue:
            name=queue.popleft()
            if name in seen:
                continue
            assert re.fullmatch(r"(hw/)?[A-Za-z0-9_.@+-]+\.so",name),name
            seen.add(name)
            if name in keep_pie and (pie/name).is_file():
                selected[name]=("pie",pie/name)
                continue
            if (source/name).is_file():
                selected[name]=("a40-vendor",source/name)
            elif (recovered/"lib64"/name).is_file():
                selected[name]=("a40-system",recovered/"lib64"/name)
            else:
                locations=[f"system/lib64/{name}",f"system/vendor/lib64/{name}"]
                path=next((entry for entry in locations if entry in ota_names),None)
                if path is None:
                    missing.add(name)
                    continue
                fetch[name]=path
                continue
            deps[name]=re.findall(r"\(NEEDED\).*?\[(.*?)\]",elf(selected[name][1],"-dW"))
            queue.extend(deps[name])
        if not fetch:
            break
        subset=temp/f"camera-{batch}.ozip"
        batch+=1
        with ZipFile(subset,"w") as z:
            for name in ["boot.img", *sorted(set(fetch.values()))]:
                z.writestr(name,ota.read(name))
        output=run([executable,decoder,subset],cwd=temp,env={**os.environ,"PYTHONPATH":str(temp)},
                   capture_output=True,text=True,timeout=100)
        if output.returncode!=0:
            raise RuntimeError(f"decoder batch failed: {batch}")
        with ZipFile(subset.with_suffix(".zip")) as decoded:
            assert decoded.testzip() is None
            for name,entry in fetch.items():
                data=decoded.read(entry)
                if not data.startswith(b"\x7fELF"):
                    # Non-ELF entries on this OTA are symlink descriptions.
                    link=data.decode(errors="replace").lstrip("/")
                    if link.startswith("system/vendor/lib64/"):
                        vendor_candidate=source/link.removeprefix("system/vendor/lib64/")
                        if vendor_candidate.is_file():
                            data=vendor_candidate.read_bytes()
                    if not data.startswith(b"\x7fELF"):
                        missing.add(name)
                        continue
                dest=recovered/"lib64"/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(data)
                selected[name]=("a40-ota",dest)
                deps[name]=re.findall(r"\(NEEDED\).*?\[(.*?)\]",elf(dest,"-dW"))
                queue.extend(deps[name])

    def symbols(path):
        exported,required=set(),set()
        for row in map(str.split,elf(path,"--dyn-syms","-W").splitlines()):
            if len(row)<8 or row[4] not in {"GLOBAL","WEAK"} or not re.fullmatch(r"\d+:",row[0]): continue
            symbol=row[7].split("@",1)[0]
            if row[6]!="UND": exported.add(symbol)
            elif row[4]=="GLOBAL": required.add(symbol)
        return exported,required

    sc={name:symbols(path) for name,(_,path) in selected.items()}
    all_exports=set().union(*(out for out,_ in sc.values()))
    with (root/"legacy-closure.tsv").open("w") as out:
        out.write("library\tsource\tsha256\tDT_NEEDED\n")
        for name,(origin,path) in sorted(selected.items()):
            out.write(f"{name}\t{origin}\t{sha256(path.read_bytes()).hexdigest()}\t{','.join(deps.get(name,[]))}\n")
    with (root/"unresolved.tsv").open("w") as out:
        out.write("consumer\tmissing strong symbol\n")
        for name,(_,need) in sorted(sc.items()):
            if selected[name][0]=="pie": continue
            for symbol in sorted(need-all_exports):
                out.write(f"{name}\t{symbol}\n")
    (root/"missing-libraries.txt").write_text("".join(f"{name}\n" for name in sorted(missing)))
    with tarfile.open(root/"a40-camera-extra.tar.gz","w:gz") as packed:
        for name,(origin,path) in sorted(selected.items()):
            if origin=="a40-ota":
                packed.add(path,arcname=f"lib64/{name}")
    stage=root/"qemu-root"
    for name,(origin,path) in sorted(selected.items()):
        dest=stage/("system/lib64" if origin=="pie" else "vendor/lib64/a83_camera")/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(path.read_bytes())
    print("Resolved",len(selected),"libraries,",len(missing),"missing")
    print("Additional OTA ELF objects:",sum(origin=="a40-ota" for origin,_ in selected.values()))
    print("Missing libraries:",", ".join(sorted(missing)) or "-")
