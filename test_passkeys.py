import unittest, hashlib, hmac, json, secrets, struct
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
import cbor2
import passkeys as p

class PasskeyTests(unittest.TestCase):
    def setUp(self):
        p.PENDING.clear();p.ENROLL.clear();self.key=b'test-credential-key';self.token='session-1';self.id=secrets.token_bytes(32)
        self.priv=ec.generate_private_key(ec.SECP256R1());pub=self.priv.public_key().public_numbers()
        self.cose=cbor2.dumps({1:2,3:-7,-1:1,-2:pub.x.to_bytes(32,'big'),-3:pub.y.to_bytes(32,'big')})
        self.rph=hashlib.sha256(p.RP_ID.encode()).digest()
    def client(self,opts,mode,origin=p.ORIGIN,cross=False):
        return json.dumps({'type':'webauthn.'+mode,'challenge':opts['publicKey']['challenge'],'origin':origin,'crossOrigin':cross},separators=(',',':')).encode()
    def registration(self,opts,uv=True,origin=p.ORIGIN,cross=False):
        client=self.client(opts,'create',origin,cross)
        data=self.rph+bytes([0x45 if uv else 0x41])+struct.pack('>I',0)+b'\x00'*16+struct.pack('>H',len(self.id))+self.id+self.cose
        return {'id':p.b64(self.id),'rawId':p.b64(self.id),'type':'public-key','response':{'clientDataJSON':p.b64(client),'attestationObject':p.b64(cbor2.dumps({'fmt':'none','attStmt':{},'authData':data}))}}
    def assertion(self,opts,uv=True,origin=p.ORIGIN,wrong_sig=False,cross=False):
        client=self.client(opts,'get',origin,cross);data=self.rph+bytes([0x05 if uv else 0x01])+struct.pack('>I',1)
        key=ec.generate_private_key(ec.SECP256R1()) if wrong_sig else self.priv
        sig=key.sign(data+hashlib.sha256(client).digest(),ec.ECDSA(hashes.SHA256()))
        return {'id':p.b64(self.id),'rawId':p.b64(self.id),'type':'public-key','response':{'clientDataJSON':p.b64(client),'authenticatorData':p.b64(data),'signature':p.b64(sig),'userHandle':p.b64(hmac.new(self.key,b'TN_PASSKEY_ACCOUNT_V1',hashlib.sha256).digest())}}
    def enroll(self):
        p.authorize_enrollment(self.token);o=p.begin('register',self.key,self.token);v=p.finish('register',self.key,self.token,o['nonce'],self.registration(o));return p.read(self.key,p.cookie(v)),v
    def test_register_and_login(self):
        rec,ticket=self.enroll();self.assertTrue(rec);o=p.begin('login',self.key,rec['binding'],rec);new=p.finish('login',self.key,rec['binding'],o['nonce'],self.assertion(o),rec);self.assertEqual(p.read(self.key,p.cookie(new))['count'],1)
        with self.assertRaises(ValueError):p.finish('login',self.key,rec['binding'],o['nonce'],self.assertion(o),rec)
        self.assertIsNone(p.read(b'rotated',p.cookie(ticket)))
        self.assertIsNone(p.read(self.key,p.cookie(ticket+'x')))
    def test_unauthorized_enrollment(self):
        with self.assertRaises(ValueError):p.begin('register',self.key,self.token)
    def test_registration_uv_origin_and_crossorigin(self):
        for kwargs in ({'uv':False},{'origin':'https://evil.example'},{'cross':True}):
            p.authorize_enrollment(self.token);o=p.begin('register',self.key,self.token)
            with self.assertRaises(Exception):p.finish('register',self.key,self.token,o['nonce'],self.registration(o,**kwargs))
    def test_authentication_uv_origin_signature_crossorigin(self):
        rec,_=self.enroll()
        for kwargs in ({'uv':False},{'origin':'https://evil.example'},{'wrong_sig':True},{'cross':True}):
            o=p.begin('login',self.key,rec['binding'],rec)
            with self.assertRaises(Exception):p.finish('login',self.key,rec['binding'],o['nonce'],self.assertion(o,**kwargs),rec)
    def test_wrong_binding(self):
        rec,_=self.enroll();o=p.begin('login',self.key,rec['binding'],rec)
        with self.assertRaises(ValueError):p.finish('login',self.key,'other-browser',o['nonce'],self.assertion(o),rec)
    def test_existing_session(self):
        import server
        server.test_session_tokens()
        self.assertIn('Face ID',server.login_page(registered=True));self.assertIn('name="password"',server.login_page())
if __name__=='__main__':unittest.main()

class HandlerTests(unittest.TestCase):
    def test_http_password_and_enrollment_security(self):
        import server, os, threading, http.client, urllib.parse
        from unittest.mock import patch
        with patch.dict(os.environ,{'TRADE_NOTE_DIAG_KEY':'test-only-password-1234567890'}):
            server.LAST_LOGIN=0
            h=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            th=threading.Thread(target=h.serve_forever,daemon=True);th.start()
            def call(method,path,body=None,headers=None):
                c=http.client.HTTPConnection('127.0.0.1',h.server_port,timeout=3)
                try:
                    c.request(method,path,body,headers or {});r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
                finally:c.close()
            try:
                self.assertEqual(call('GET','/passkey/setup')[0],303)
                self.assertEqual(call('POST','/passkey/register/begin','{}',{'Origin':p.ORIGIN,'Content-Type':'application/json'})[0],403)
                st,hdr,body=call('POST','/login',urllib.parse.urlencode({'password':os.environ['TRADE_NOTE_DIAG_KEY'],'enroll':'1'}),{'Content-Type':'application/x-www-form-urlencoded'})
                self.assertEqual(st,303);self.assertEqual(hdr['Location'],'/passkey/setup');cookie=hdr['Set-Cookie'].split(';')[0]
                self.assertIn('Secure; HttpOnly; SameSite=Strict',hdr['Set-Cookie']);self.assertIn('Face ID'.encode(),call('GET','/passkey/setup',headers={'Cookie':cookie})[2])
                self.assertEqual(call('POST','/passkey/register/begin','{}',{'Origin':'https://evil.example','Content-Type':'application/json','Cookie':cookie})[0],403)
                self.assertEqual(call('POST','/passkey/register/begin','{}',{'Origin':p.ORIGIN,'Content-Type':'application/json','Cookie':cookie})[0],200)
            finally:h.shutdown();h.server_close();th.join()
