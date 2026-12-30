"""Optional, single-account, browser-bound WebAuthn. No private key or broker data stored."""
import base64, hashlib, hmac, json, secrets, threading, time
from http.cookies import SimpleCookie
try:
    import webauthn
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, AuthenticatorAttachment,
        ResidentKeyRequirement, UserVerificationRequirement, PublicKeyCredentialDescriptor)
except ImportError:
    webauthn = None

ORIGIN = 'https://trade-note.onrender.com'
RP_ID = 'trade-note.onrender.com'
TICKET = '__Host-tn_passkey'
TTL = 180*86400
CHALLENGE_TTL = 120
LOCK = threading.Lock()
PENDING = {}
ENROLL = {}

def b64(v): return base64.urlsafe_b64encode(v).decode().rstrip('=')
def unb64(v): return base64.urlsafe_b64decode(v+'='*((-len(v))%4))
def digest(key, msg): return hmac.new(key, b'TN_PASSKEY_V1:'+msg, hashlib.sha256).hexdigest()
def cookie(value, ttl=TTL):
    return f'{TICKET}={value}; Max-Age={ttl}; Path=/; Secure; HttpOnly; SameSite=Strict'
def seal(key, credential_id, public_key, count):
    data=b64(json.dumps({'id':b64(credential_id),'pk':b64(public_key),'count':count,'exp':int(time.time())+TTL},separators=(',',':')).encode())
    if len(data)>2600: raise ValueError('credential too large')
    return data+'.'+digest(key,data.encode())
def read(key, header):
    try:
        jar=SimpleCookie(); jar.load(header or ''); raw=jar[TICKET].value
        if len(raw)>3000: return None
        body,sig=raw.split('.')
        if not hmac.compare_digest(digest(key,body.encode()),sig): return None
        v=json.loads(unb64(body))
        if v['exp']<=time.time() or not isinstance(v['count'],int) or v['count']<0: return None
        if not (0<len(unb64(v['id']))<=1024 and 0<len(unb64(v['pk']))<=2048): return None
        v['binding']=hashlib.sha256(raw.encode()).hexdigest(); return v
    except Exception: return None

def prune(now):
    for d in (PENDING,ENROLL):
        for k,v in list(d.items()):
            if v[0]<=now: d.pop(k,None)

def authorize_enrollment(token):
    with LOCK:
        now=time.monotonic(); prune(now)
        if len(ENROLL)>=64: raise ValueError('busy')
        ENROLL[token]=(now+300,)

def enrollment_allowed(token):
    with LOCK:
        prune(time.monotonic()); return bool(token and token in ENROLL)

def begin(mode, key, binding, record=None):
    if not webauthn or not binding: raise ValueError('unavailable')
    challenge=secrets.token_bytes(32); nonce=secrets.token_urlsafe(32)
    if mode=='register':
        if not enrollment_allowed(binding): raise ValueError('fresh password required')
        opts=webauthn.generate_registration_options(rp_id=RP_ID,rp_name='TRADE NOTE',user_name='trade-note',
            user_id=hmac.new(key,b'TN_PASSKEY_ACCOUNT_V1',hashlib.sha256).digest(),user_display_name='TRADE NOTE',
            challenge=challenge,timeout=60000, authenticator_selection=AuthenticatorSelectionCriteria(
              authenticator_attachment=AuthenticatorAttachment.PLATFORM,resident_key=ResidentKeyRequirement.REQUIRED,
              require_resident_key=True,user_verification=UserVerificationRequirement.REQUIRED))
    elif mode=='login' and record:
        opts=webauthn.generate_authentication_options(rp_id=RP_ID,challenge=challenge,timeout=60000,
            allow_credentials=[PublicKeyCredentialDescriptor(id=unb64(record['id']))],user_verification=UserVerificationRequirement.REQUIRED)
    else: raise ValueError('invalid')
    with LOCK:
        now=time.monotonic(); prune(now)
        if len(PENDING)>=256: raise ValueError('busy')
        PENDING[nonce]=(now+CHALLENGE_TTL,mode,binding,challenge)
    return {'nonce':nonce,'publicKey':json.loads(webauthn.options_to_json(opts))}

def finish(mode,key,binding,nonce,credential,record=None):
    with LOCK:
        now=time.monotonic(); prune(now); pending=PENDING.pop(nonce,None)
        if not pending or pending[1]!=mode or not hmac.compare_digest(pending[2],binding): raise ValueError('challenge')
        if mode=='register' and not ENROLL.pop(binding,None): raise ValueError('fresh password required')
    challenge=pending[3]
    if json.loads(unb64(credential['response']['clientDataJSON'])).get('crossOrigin',False): raise ValueError('cross origin')
    if mode=='register':
        verified=webauthn.verify_registration_response(credential=credential,expected_challenge=challenge,
          expected_rp_id=RP_ID,expected_origin=ORIGIN,require_user_presence=True,require_user_verification=True)
        if unb64(credential['rawId'])!=verified.credential_id: raise ValueError('credential mismatch')
        return seal(key,verified.credential_id,verified.credential_public_key,verified.sign_count)
    if mode=='login' and record:
        if unb64(credential['rawId'])!=unb64(record['id']): raise ValueError('credential mismatch')
        handle=credential['response'].get('userHandle')
        if handle and not hmac.compare_digest(unb64(handle),hmac.new(key,b'TN_PASSKEY_ACCOUNT_V1',hashlib.sha256).digest()): raise ValueError('user mismatch')
        verified=webauthn.verify_authentication_response(credential=credential,expected_challenge=challenge,
          expected_rp_id=RP_ID,expected_origin=ORIGIN,credential_public_key=unb64(record['pk']),
          credential_current_sign_count=record['count'],require_user_verification=True)
        return seal(key,verified.credential_id,unb64(record['pk']),verified.new_sign_count)
    raise ValueError('invalid')
