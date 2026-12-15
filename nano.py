#!/usr/bin/env python3
"""ASTRA Router Nano: source preparation and offline checks; never flashes devices."""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

PIN = '44e2dab65eb2ad78bea78a2adce7040fd8a3d22a'
BOARD = 'TL_WR840N-V5_RU'
HWREV = 0x283
MAX = 0x3b0000
DECLARED = 0x3d0000
SALT = bytes.fromhex('dcd73aa5c39598fbdcf9e7f40eae4737')
BOARD_DIR = Path('trunk/configs/boards/TPLINK') / BOARD
TEMPLATE = Path('trunk/configs/templates/tplink/tl_wr840n-v5_ru.config')
KERNEL = BOARD_DIR / 'kernel-3.4.x.config'
KERNEL_TARGET = BOARD_DIR.parent / 'TL_WR840N-V5/kernel-3.4.x.config'
PARTITIONS = BOARD_DIR / 'partitions.config'
PARTITION_TARGET = BOARD_DIR.parent / 'pt_tplink_4m.config'
BUILD = Path('trunk/build_firmware.sh')
DEFAULTS = Path('trunk/user/shared/defaults.c')
INADYN = Path('trunk/user/inadyn/Makefile')
BLOBS = {TEMPLATE:'bdb670d5a01c41e6b07f53019651c6ba5bb29542', KERNEL:'337ecd8f828e255f48c0ba975013a12b6a6eff6b', KERNEL_TARGET:'71521a523cea4c4e5128c1af1bf6450455156a0c', PARTITIONS:'ffe2789aee9ba250abead095e3657969267c242a', PARTITION_TARGET:'b7159c27842634069057bfc6e84c4168cf9d7380', BOARD_DIR/'board.mk':'982d7b30bfe09c37c5dbbb31be3b9fd81a3bbab6', BUILD:'b29bfa84101c6e3e6e864cc20ca23b41c1c5bf70', DEFAULTS:'245d70b101753fb44baed1aa21f57e10b16a0a21', INADYN:'81128400048d0127834bc85ff5311f02b84e5859'}

class Reject(ValueError):
    pass

def require(ok, why):
    if not ok:
        raise Reject(why)

def blob_hash(path):
    # Git stores symlink target bytes, not the contents of the referred file.
    data = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()

def verify_blob(path, expected, link_target=None):
    if link_target is None:
        require(path.is_file() and not path.is_symlink(), f'expected regular source file: {path}')
    else:
        require(path.is_symlink() and os.readlink(path)==link_target, f'wrong source symlink: {path}')
    require(blob_hash(path)==expected, f'wrong source blob: {path}')

def values(text):
    found = {}
    for line in text.splitlines():
        m = re.fullmatch(r'(CONFIG_\w+)=(.*)', line)
        n = re.fullmatch(r'# (CONFIG_\w+) is not set', line)
        commented = re.fullmatch(r'#\s*(CONFIG_\w+)=.*', line)
        if m:
            found[m[1]] = m[2].strip('"')
        elif n:
            found[n[1]] = 'n'
        elif commented:
            found.setdefault(commented[1], 'n')
    return found

def edit(text, overrides, kernel=False):
    names = set(overrides)
    lines = []
    for line in text.splitlines():
        m = re.match(r'^(?:#\s*)?(CONFIG_\w+)(?:=| is not set$)', line)
        if m and m[1] in names:
            continue
        lines.append(line)
    lines += ['', '# ASTRA Nano overrides']
    lines += [f'# {k} is not set' if kernel and v == 'n' else f'{k}={v}' for k,v in overrides.items()]
    return '\n'.join(lines)+'\n'

def configs(template, kernel, profile):
    v = values(template)
    require(v.get('CONFIG_VENDOR')=='TPLINK' and v.get('CONFIG_PRODUCT')=='MT7628' and v.get('CONFIG_FIRMWARE_PRODUCT_ID')==BOARD and v.get('CONFIG_FIRMWARE_WIFI2_DRIVER')=='4.0', 'wrong product or Wi-Fi driver')
    # Retain board-specific defaults; remove all listed optional userland features.
    f = {k:'n' for k in v if k.startswith('CONFIG_FIRMWARE_INCLUDE_')}
    f.update({'CONFIG_FIRMWARE_INCLUDE_QOS':'y','CONFIG_FIRMWARE_INCLUDE_IFB':'y',
              'CONFIG_FIRMWARE_INCLUDE_DROPBEAR':'y','CONFIG_FIRMWARE_ENABLE_IPV6':'y',
              'CONFIG_FIRMWARE_INCLUDE_SHORTCUT_FE':'n','CONFIG_FIRMWARE_CPU_SLEEP':'n',
              'CONFIG_CC_OPTIMIZE_FOR_SIZE':'y','CONFIG_FIRMWARE_ENABLE_USB':'n',
              'CONFIG_FIRMWARE_INCLUDE_OPENSSH':'n','CONFIG_FIRMWARE_INCLUDE_IPSET':'n'})
    k = {'CONFIG_NET_SCHED':'y','CONFIG_NET_SCH_CAKE':'y' if profile=='cake' else 'n',
         'CONFIG_NET_SCH_FQ_CODEL':'y','CONFIG_NET_SCH_CODEL':'y','CONFIG_NET_SCH_HTB':'y',
         'CONFIG_NET_SCH_TBF':'y','CONFIG_NET_SCH_INGRESS':'y','CONFIG_NET_CLS':'y',
         'CONFIG_NET_CLS_U32':'y','CONFIG_NET_CLS_ACT':'y','CONFIG_NET_ACT_MIRRED':'y',
         'CONFIG_IFB':'y','CONFIG_SHORTCUT_FE':'n'}
    # Keep other board-specific kernel flags unchanged.
    return edit(template,f),edit(kernel,k,True)

def harden_defaults(text):
    def set_key(src, key, target, expected):
        pat = r'(\{\s*"'+re.escape(key)+r'"\s*,\s*")([^"\n]+)("\s*\})'
        hits = list(re.finditer(pat,src))
        require([m[2] for m in hits]==expected,f'unexpected defaults for {key}')
        return re.sub(pat,lambda m:m[1]+target+m[3],src)
    # net.c is_hwnat_allow(): 2 (not 0) disables HW NAT.
    text=set_key(text,'hw_nat_mode','2',['4','1'])
    text=set_key(text,'upnp_enable_x','0',['1'])
    for key, target in [('fw_enable_x','1'),('misc_http_x','0'),('https_wopen','0'),('sshd_wopen','0'),('sshd_enable','0'),('sw_nat_mode','0'),('sfe_enable','0')]:
        text=set_key(text,key,target,[target])
    return text

def fix_inadyn_ssl(text):
    # GNU make treats the nonempty string "n" as true in $(if ...).
    old = '$(if $(CONFIG_FIRMWARE_INCLUDE_DDNS_SSL),--enable-openssl,--disable-ssl)'
    new = '$(if $(filter y,$(CONFIG_FIRMWARE_INCLUDE_DDNS_SSL)),--enable-openssl,--disable-ssl)'
    require(text.count(old)==1,'unexpected inadyn SSL expression')
    return text.replace(old,new)

def prepare(src, profile):
    require(subprocess.check_output(['git','-C',str(src),'rev-parse','HEAD'],text=True).strip()==PIN,'source commit mismatch')
    require(not subprocess.check_output(['git','-C',str(src),'status','--porcelain'],text=True).strip(),'source checkout not clean')
    links = {PARTITIONS:'../pt_tplink_4m.config', KERNEL:'../TL_WR840N-V5/kernel-3.4.x.config'}
    for rel,h in BLOBS.items():
        verify_blob(src/rel, h, links.get(rel))
    p=(src/BOARD_DIR/'partitions.config').read_text()
    require(re.search(r'"Firmware",\s*offset:\s*0x20000,\s*size:\s*0x3B0000,',p,re.I),'wrong flash partition layout')
    b=(src/BOARD_DIR/'board.mk').read_text()
    for item in ['TPLINK_HWID=0x08400005','TPLINK_HWREV=0x283','TPLINK_HWREVADD=0x5','TPLINK_FLASHLAYOUT=4Mmtk','TPLINK_HVERSION=3']:
        require(item in b.splitlines(),f'board mismatch: {item}')
    fw,kr=configs((src/TEMPLATE).read_text(),(src/KERNEL).read_text(),profile)
    (src/'trunk/.config').write_text(fw)
    (src/KERNEL_TARGET).write_text(kr)
    # The original script does not propagate a failed make dep.
    path=src/BUILD
    old=path.read_text(); require(old.count('\nmake dep\n')==1,'unexpected build script')
    path.write_text(old.replace('\nmake dep\n','\nmake dep || exit 1\n'))
    defaults=src/DEFAULTS
    defaults.write_text(harden_defaults(defaults.read_text()))
    inadyn=src/INADYN
    inadyn.write_text(fix_inadyn_ssl(inadyn.read_text()))
    print(f'Prepared {BOARD} {profile} from {PIN}; build and flash unverified.')

def inspect_image(data):
    require(512 < len(data) <= MAX,'file too large or too short for Firmware partition')
    require(data[:4] == b'\x03\x00\x00\x00','not TP-Link V3 header')
    require(struct.unpack_from('>III',data,0x34)==(0x08400005,HWREV,5),'wrong hardware ID/revision; only V5_RU accepted')
    total,ko,kl,ro,rl,bo,bl=struct.unpack_from('>7I',data,0x70)
    require(total==DECLARED,'unexpected declared flash-layout length')
    require(bo==0 and bl==0,'bootloader-containing image rejected')
    require(ko==512 and kl>0 and ko+kl<=ro and rl>0 and ro+rl<=len(data),'invalid kernel/rootfs ranges')
    require(data[ro:ro+4]==b'hsqs','not little-endian SquashFS')
    require(data[0x8c:0x8e]==b'\x55\xaa' and data[0x90]==0xa5,'invalid header markers')
    signed=data[:0x40]+SALT+data[0x50:]
    require(hashlib.md5(signed).digest()==data[0x40:0x50],'TP-Link header checksum mismatch')
    return {'bytes':len(data),'partition_bytes':MAX,'remaining_bytes':MAX-len(data),'declared_header_length':total,'kernel_offset':ko,'kernel_bytes':kl,'rootfs_offset':ro,'rootfs_bytes':rl,'sha256':hashlib.sha256(data).hexdigest(),'hardware_id':'0x08400005','hardware_revision':hex(HWREV),'status':'STATIC_CANDIDATE_NOT_FLASH_APPROVED'}

# Exact paths and link targets come from the pinned component Makefiles.
ROOTFS_ELFS = ('bin/tc', 'usr/bin/dropbearmulti', 'usr/sbin/dnsmasq',
               'usr/sbin/httpd', 'bin/xtables-legacy-multi')
ROOTFS_LINKS = {'usr/sbin/dropbear':'/usr/bin/dropbearmulti',
                'bin/iptables':'xtables-legacy-multi'}

def verify_rootfs(root):
    # Do not dereference firmware absolute symlinks on the build host.
    # Require real parent directories and explicit in-image ELF targets.
    def entry(rel):
        path=root
        for part in Path(rel).parts[:-1]:
            path=path/part
            require(path.is_dir() and not path.is_symlink(),f'rootfs parent missing or symlink: {path.relative_to(root)}')
        return root/rel
    evidence={}
    for rel in ROOTFS_ELFS:
        p=entry(rel)
        require(p.is_file() and not p.is_symlink(),f'packed rootfs ELF missing: {rel}')
        require(p.stat().st_mode & 0o111,f'packed rootfs file not executable: {rel}')
        data=p.read_bytes()
        require(len(data)>=20 and data[:6]==b'\x7fELF\x01\x01' and struct.unpack_from('<H',data,18)[0]==8,
                f'packed rootfs not 32-bit little-endian MIPS ELF: {rel}')
        evidence[rel]={'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    for rel,target in ROOTFS_LINKS.items():
        p=entry(rel)
        require(p.is_symlink() and os.readlink(p)==target,f'packed rootfs link missing or wrong: {rel} -> {target}')
        evidence[rel]={'link':target}
    return evidence

def verify_packed_rootfs(data, report, unsquashfs):
    # Verify the actual header-bounded SquashFS, not a staging-tree glob.
    require(unsquashfs.is_file(),'pinned build unsquashfs missing')
    with tempfile.TemporaryDirectory() as tmp:
        image=Path(tmp)/'rootfs.squashfs'
        root=Path(tmp)/'root'
        start=report['rootfs_offset']
        image.write_bytes(data[start:start+report['rootfs_bytes']])
        subprocess.run([str(unsquashfs),'-no-progress','-strict-errors','-d',str(root),str(image),
                        *ROOTFS_ELFS,*ROOTFS_LINKS],check=True)
        return verify_rootfs(root)

def verify(src, profile, out):
    trunk=src/'trunk'
    fw=values((trunk/'.config').read_text()); k=values((trunk/'linux-3.4.x/.config').read_text())
    require(fw.get('CONFIG_FIRMWARE_PRODUCT_ID')==BOARD,'final build product mismatch')
    for key in ('QOS','IFB','DROPBEAR'):
        require(fw.get('CONFIG_FIRMWARE_INCLUDE_'+key)=='y',f'missing build flag {key}')
    for key in ('NET_SCHED','NET_SCH_FQ_CODEL','NET_SCH_HTB','NET_SCH_TBF','NET_SCH_INGRESS','NET_CLS_U32','NET_CLS_ACT','NET_ACT_MIRRED','IFB'):
        require(k.get('CONFIG_'+key)=='y',f'final kernel config lacks {key}')
    require(k.get('CONFIG_NET_SCH_CAKE','n')==('y' if profile=='cake' else 'n'),'wrong CAKE config')
    require(fw.get('CONFIG_FIRMWARE_INCLUDE_SHORTCUT_FE')=='n' and k.get('CONFIG_SHORTCUT_FE','n')=='n','shortcut forwarding enabled')
    d=(src/DEFAULTS).read_text()
    for key, wanted, count in [('hw_nat_mode','2',2),('upnp_enable_x','0',1),('fw_enable_x','1',1),('misc_http_x','0',1),('https_wopen','0',1),('sshd_wopen','0',1),('sshd_enable','0',1)]:
        require(re.findall(r'\{\s*"'+re.escape(key)+r'"\s*,\s*"([^"\n]+)"\s*\}',d)==[wanted]*count, f'wrong final source defaults: {key}')
    tc=trunk/'romfs/bin/tc'; require(tc.is_file(),'tc missing from rootfs')
    elf=tc.read_bytes()[:20]
    require(elf[:6]==b'\x7fELF\x01\x01' and len(elf)>=20 and struct.unpack_from('<H',elf,18)[0]==8,'tc is not 32-bit little-endian MIPS ELF')
    candidates=list((trunk/'images').glob('*.bin'))
    require(len(candidates)==1,'expected exactly one .bin image; no guessing')
    data=candidates[0].read_bytes()
    report=inspect_image(data)
    report['packed_rootfs']=verify_packed_rootfs(data,report,trunk/'tools/mksquashfs_xz/unsquashfs')
    report.update({'source_commit':PIN,'board':BOARD,'profile':profile,'note':'Static structure only; stock updater acceptance, boot, security, recovery and performance not verified.'})
    out.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(candidates[0],out/'EXPERIMENTAL-NOT-FLASH-APPROVED.bin')
    shutil.copyfile(trunk/'.config',out/'firmware.config')
    shutil.copyfile(trunk/'linux-3.4.x/.config',out/'kernel.config')
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('command',choices=['prepare','verify','inspect']); ap.add_argument('path',type=Path); ap.add_argument('--profile',choices=['cake','fq'],default='cake'); ap.add_argument('--out',type=Path)
    a=ap.parse_args()
    try:
        if a.command=='prepare':prepare(a.path.resolve(),a.profile)
        elif a.command=='verify':
            require(a.out is not None,'--out required');verify(a.path.resolve(),a.profile,a.out)
        else: print(json.dumps(inspect_image(a.path.read_bytes()),indent=2))
    except (Reject,OSError,subprocess.CalledProcessError) as e:
        ap.exit(1,f'REJECTED: {e}\n')
if __name__=='__main__':main()
