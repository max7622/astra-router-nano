import hashlib
import struct
import tempfile
import subprocess
from pathlib import Path
import unittest
from nano import BOARD, MAX, DECLARED, SALT, Reject, configs, values, inspect_image, edit, harden_defaults, blob_hash, verify_blob, BLOBS, PARTITIONS, PARTITION_TARGET, KERNEL, KERNEL_TARGET, HWREV, fix_inadyn_ssl, verify_rootfs, ROOTFS_ELFS, ROOTFS_LINKS


def specimen():
    # Synthetic header only: not real firmware, never write it to a device.
    b=bytearray(2048); b[:4]=b'\x03\0\0\0'; struct.pack_into('>III',b,0x34,0x08400005,0x283,5)
    struct.pack_into('>7I',b,0x70,DECLARED,512,256,1024,512,0,0)
    b[0x8c:0x8e]=b'\x55\xaa';b[0x90]=0xa5;b[1024:1028]=b'hsqs'
    return sign(b)

def sign(b):
    b[0x40:0x50]=SALT;b[0x40:0x50]=hashlib.md5(b).digest();return b

class Tests(unittest.TestCase):
    def test_pinned_partition_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp); link=src/PARTITIONS; target=src/PARTITION_TARGET
            link.parent.mkdir(parents=True)
            target.write_bytes(b'fixture')
            link.symlink_to('../pt_tplink_4m.config')
            verify_blob(link, BLOBS[PARTITIONS], '../pt_tplink_4m.config')
            target_hash=blob_hash(target)
            verify_blob(target, target_hash)
            target.write_bytes(b'modified')
            with self.assertRaises(Reject):verify_blob(target, target_hash)
            link.unlink(); link.symlink_to(target)
            with self.assertRaises(Reject):verify_blob(link, BLOBS[PARTITIONS], '../pt_tplink_4m.config')
            link.unlink(); link.write_bytes(b'../pt_tplink_4m.config')
            with self.assertRaises(Reject):verify_blob(link, BLOBS[PARTITIONS], '../pt_tplink_4m.config')
            link.unlink(); link.symlink_to('../pt_tplink_4m.config')
            with self.assertRaises(Reject):verify_blob(link, BLOBS[PARTITIONS])
    def test_inadyn_ssl_make_semantics(self):
        expression='$(if $(CONFIG_FIRMWARE_INCLUDE_DDNS_SSL),--enable-openssl,--disable-ssl)'
        source='all:\n\t@echo '+expression+'\n'
        fixed=fix_inadyn_ssl(source)
        for value, expected in [('y','--enable-openssl'),('n','--disable-ssl'),('','--disable-ssl')]:
            actual=subprocess.check_output(['make','-s','-f','-','CONFIG_FIRMWARE_INCLUDE_DDNS_SSL='+value],input=fixed,text=True).strip()
            self.assertEqual(actual,expected)
        with self.assertRaises(Reject):fix_inadyn_ssl('changed source')
    def test_packed_rootfs_multicall_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            elf=bytearray(64); elf[:6]=b'\x7fELF\x01\x01'; struct.pack_into('<H',elf,18,8)
            for rel in ROOTFS_ELFS:
                p=root/rel; p.parent.mkdir(parents=True,exist_ok=True)
                p.write_bytes(elf); p.chmod(0o755)
            for rel,target in ROOTFS_LINKS.items():
                (root/rel).symlink_to(target)
            evidence=verify_rootfs(root)
            self.assertEqual(evidence['usr/sbin/dropbear']['link'],'/usr/bin/dropbearmulti')
            self.assertEqual(evidence['bin/iptables']['link'],'xtables-legacy-multi')
            link=root/'usr/sbin/dropbear'
            link.unlink()
            with self.assertRaises(Reject):verify_rootfs(root)
            link.symlink_to('/usr/bin/missing')
            with self.assertRaises(Reject):verify_rootfs(root)
            link.unlink(); link.symlink_to('/usr/bin/dropbearmulti')
            binary=root/'usr/bin/dropbearmulti'
            binary.unlink()
            with self.assertRaises(Reject):verify_rootfs(root)
            binary.write_bytes(b'not MIPS ELF'); binary.chmod(0o755)
            with self.assertRaises(Reject):verify_rootfs(root)
            binary.write_bytes(elf); binary.chmod(0o644)
            with self.assertRaises(Reject):verify_rootfs(root)
            binary.chmod(0o755)
            self.assertEqual(verify_rootfs(root),evidence)
    def test_valid_structure_only(self):
        self.assertEqual(inspect_image(specimen())['status'],'STATIC_CANDIDATE_NOT_FLASH_APPROVED')
    def test_wrong_revision(self):
        b=specimen();struct.pack_into('>I',b,0x38,1)
        with self.assertRaises(Reject):inspect_image(sign(b))
    def test_bad_checksum(self):
        b=specimen();b[-1]^=1
        with self.assertRaises(Reject):inspect_image(b)
    def test_bootloader(self):
        b=specimen();struct.pack_into('>I',b,0x88,64)
        with self.assertRaises(Reject):inspect_image(sign(b))
    def test_size(self):
        with self.assertRaises(Reject):inspect_image(bytearray(MAX+1))
    def test_overlapping_segments(self):
        b=specimen();struct.pack_into('>I',b,0x78,1000)
        with self.assertRaises(Reject):inspect_image(sign(b))
    def test_wrong_magic(self):
        b=specimen();b[1024:1028]=b'xxxx'
        with self.assertRaises(Reject):inspect_image(sign(b))
    def test_wrong_declared(self):
        b=specimen();struct.pack_into('>I',b,0x70,0x400000)
        with self.assertRaises(Reject):inspect_image(sign(b))
    def test_config_edit_and_profiles(self):
        t='CONFIG_VENDOR=TPLINK\nCONFIG_PRODUCT=MT7628\nCONFIG_FIRMWARE_PRODUCT_ID="'+BOARD+'"\nCONFIG_FIRMWARE_WIFI2_DRIVER=4.0\nCONFIG_FIRMWARE_INCLUDE_IPSET=y\n#CONFIG_FIRMWARE_INCLUDE_QOS=y\nCONFIG_FIRMWARE_INCLUDE_QOS=n\n'
        for mode in ['cake','fq']:
            f,k=configs(t,'# CONFIG_NET_SCH_CAKE is not set\n',mode)
            self.assertEqual(values(f)['CONFIG_FIRMWARE_INCLUDE_QOS'],'y');self.assertEqual(f.count('CONFIG_FIRMWARE_INCLUDE_QOS='),1)
            self.assertEqual(values(k)['CONFIG_NET_SCH_CAKE'],'y' if mode=='cake' else 'n')
            self.assertEqual(values(f)['CONFIG_FIRMWARE_INCLUDE_IPSET'],'n')
    def test_safe_defaults(self):
        pairs=[('hw_nat_mode','4'),('hw_nat_mode','1'),('upnp_enable_x','1'),('fw_enable_x','1'),('misc_http_x','0'),('https_wopen','0'),('sshd_wopen','0'),('sshd_enable','0'),('sw_nat_mode','0'),('sfe_enable','0')]
        text='\n'.join('{ "%s", "%s" },' % p for p in pairs)
        result=harden_defaults(text)
        self.assertEqual(result.count('{ "hw_nat_mode", "2" }'),2)
        self.assertIn('{ "upnp_enable_x", "0" }',result)
        with self.assertRaises(Reject):harden_defaults(text.replace('"fw_enable_x", "1"','"fw_enable_x", "0"'))
    def test_reject_non_ru(self):
        t='CONFIG_VENDOR=TPLINK\nCONFIG_PRODUCT=MT7628\nCONFIG_FIRMWARE_PRODUCT_ID="TL_WR840N-V5"\nCONFIG_FIRMWARE_WIFI2_DRIVER=4.0\n'
        with self.assertRaises(Reject):configs(t,'', 'cake')
    def test_ru_header_metadata(self):
        self.assertEqual(HWREV,0x283)
        self.assertEqual(inspect_image(specimen())['hardware_revision'],'0x283')
    def test_pinned_ru_kernel_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp); link=src/KERNEL; target=src/KERNEL_TARGET
            link.parent.mkdir(parents=True); target.parent.mkdir(parents=True)
            target.write_bytes(b'fixture')
            link.symlink_to('../TL_WR840N-V5/kernel-3.4.x.config')
            verify_blob(link,BLOBS[KERNEL],'../TL_WR840N-V5/kernel-3.4.x.config')
            target_hash=blob_hash(target); verify_blob(target,target_hash)
            target.write_bytes(b'modified')
            with self.assertRaises(Reject):verify_blob(target,target_hash)

if __name__=='__main__':unittest.main()
