import hashlib
import struct
import unittest
from nano import BOARD, MAX, DECLARED, SALT, Reject, configs, values, inspect_image, edit, harden_defaults


def specimen():
    # Synthetic header only: not real firmware, never write it to a device.
    b=bytearray(2048); b[:4]=b'\x03\0\0\0'; struct.pack_into('>III',b,0x34,0x08400005,1,5)
    struct.pack_into('>7I',b,0x70,DECLARED,512,256,1024,512,0,0)
    b[0x8c:0x8e]=b'\x55\xaa';b[0x90]=0xa5;b[1024:1028]=b'hsqs'
    return sign(b)

def sign(b):
    b[0x40:0x50]=SALT;b[0x40:0x50]=hashlib.md5(b).digest();return b

class Tests(unittest.TestCase):
    def test_valid_structure_only(self):
        self.assertEqual(inspect_image(specimen())['status'],'STATIC_CANDIDATE_NOT_FLASH_APPROVED')
    def test_wrong_revision(self):
        b=specimen();struct.pack_into('>I',b,0x38,0x283)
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
    def test_reject_ru(self):
        with self.assertRaises(Reject):configs('CONFIG_FIRMWARE_PRODUCT_ID="TL_WR840N-V5_RU"','', 'cake')

if __name__=='__main__':unittest.main()
