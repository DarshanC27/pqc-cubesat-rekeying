"""Agreeing on the new key. All algorithms come from the `cryptography` package; only the way they are joined is from this project.

    offer   (down)  satellite's fresh X25519 public key, and its fresh ML-KEM-768 public key
    answer  (up)    ground's fresh X25519 public key, the ML-KEM-768 ciphertext, and in the "signed" design an
                    ML-DSA-65 signature over the transcript
    new key = HKDF-SHA-256(salt: secret of the old key, input: ML-KEM secret then X25519 secret, info: transcript)

The transcript is a hash over the design, both key numbers, the offer and the answer. One result feeds three keys (up,
down, and the secret for the next change) and a proof that shows the ground that the satellite has the same result.
"""
import functools, hashlib, hmac, os, struct
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem, x25519
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

LABEL = b"pqc-cubesat-rekeying experimental v1"
DESIGNS = {"classical": 1, "hybrid": 2, "signed": 3}
DESIGN_NAMES = {n: name for name, n in DESIGNS.items()}
X_LEN, KEM_PK, KEM_CT, SIG_LEN = 32, 1184, 1088, 3309
OFFER_LEN = {"classical": X_LEN, "hybrid": X_LEN + KEM_PK, "signed": X_LEN + KEM_PK}
ANSWER_LEN = {"classical": X_LEN, "hybrid": X_LEN + KEM_CT, "signed": X_LEN + KEM_CT + SIG_LEN}


class BadAnswer(Exception):
    """The answer has the wrong length or the wrong signature, or gives no secret."""


def key_set(number, material):
    """What a "command key" is here: one key for each direction and a secret that only feeds the next change."""
    return {"n": number, "up": material[:32].hex(), "down": material[32:64].hex(), "chain": material[64:96].hex()}


def launch_key(secret=None):
    """Key number 1, loaded before launch. Made at run time: there is no fixed key in this project."""
    secret = secret or os.urandom(32)
    return key_set(1, HKDF(hashes.SHA256(), 96, None, LABEL + b" launch").derive(secret))


@functools.lru_cache(maxsize=8)
def _kem_from_seed(seed):          # only saves time: the result depends on nothing but the saved seed
    return mlkem.MLKEM768PrivateKey.from_seed_bytes(seed)


def new_offer(design):
    """The satellite's fresh key pairs. Gives (private part to save, public offer to send)."""
    x = x25519.X25519PrivateKey.generate()
    private, public = {"x": x.private_bytes_raw().hex()}, x.public_key().public_bytes_raw()
    if design != "classical":
        seed = os.urandom(64)
        private["kem"] = seed.hex()
        public += _kem_from_seed(seed).public_key().public_bytes_raw()
    return private, public


def _transcript(design, old_number, change, offer, core):
    head = LABEL + struct.pack(">BHHII", DESIGNS[design], old_number, change, len(offer), len(core))
    return hashlib.sha256(head + offer + core).digest()


def _derive(old, change, secret, transcript):
    out = HKDF(hashes.SHA256(), 128, bytes.fromhex(old["chain"]), LABEL + b" key" + transcript).derive(secret)
    proof = hmac.digest(out[96:], b"the satellite holds this key" + transcript, "sha256")[:16]
    return key_set(change, out), proof


def make_answer(design, old, change, offer, signer=None):
    """The ground's side. Gives (answer to send, new key, proof to expect)."""
    if len(offer) != OFFER_LEN[design]:
        raise BadAnswer("the offer has the wrong length")
    x = x25519.X25519PrivateKey.generate()
    core, secret = x.public_key().public_bytes_raw(), b""
    if design != "classical":
        secret, ciphertext = mlkem.MLKEM768PublicKey.from_public_bytes(offer[X_LEN:]).encapsulate()
        core += ciphertext
    secret += x.exchange(x25519.X25519PublicKey.from_public_bytes(offer[:X_LEN]))
    transcript = _transcript(design, old["n"], change, offer, core)
    key, proof = _derive(old, change, secret, transcript)
    return core + (signer.sign(transcript, LABEL) if design == "signed" else b""), key, proof


def take_answer(design, old, change, private, offer, answer, ground_public=None):
    """The satellite's side. Gives (new key, proof), or raises BadAnswer."""
    if len(answer) != ANSWER_LEN[design]:
        raise BadAnswer("length")
    core = answer[:ANSWER_LEN["classical" if design == "classical" else "hybrid"]]
    transcript = _transcript(design, old["n"], change, offer, core)
    if design == "signed":
        try:
            ground_public.verify(answer[len(core):], transcript, LABEL)
        except InvalidSignature:
            raise BadAnswer("signature") from None
    secret = b""
    if design != "classical":
        secret = _kem_from_seed(bytes.fromhex(private["kem"])).decapsulate(core[X_LEN:])
    try:
        secret += x25519.X25519PrivateKey.from_private_bytes(bytes.fromhex(private["x"])).exchange(
            x25519.X25519PublicKey.from_public_bytes(core[:X_LEN]))
    except ValueError:
        raise BadAnswer("X25519 gave no secret") from None
    return _derive(old, change, secret, transcript)


def signing_pair():
    """The ground's long-term signing key. The satellite gets the public half before launch."""
    key = mldsa.MLDSA65PrivateKey.generate()
    return key, key.public_key()
